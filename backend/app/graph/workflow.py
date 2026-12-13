from datetime import datetime, timezone
import logging
from typing import Awaitable, Callable, Optional
from uuid import UUID

from langgraph.graph import StateGraph, START, END
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import models
from app.graph import event_queue
from app.graph.nodes.hypothesis import hypothesis_node
from app.graph.nodes.investigator import investigator_node
from app.graph.nodes.synthesizer import synthesizer_node
from app.graph.nodes.triage import triage_node
from app.graph.state import IncidentState

logger = logging.getLogger(__name__)

EmitCallback = Callable[[str, dict], Awaitable[None]]


def build_investigation_graph(
    db: AsyncSession,
    emit: Optional[EmitCallback] = None,
) -> StateGraph:
    """Construct and compile the LangGraph investigation workflow."""
    workflow = StateGraph(IncidentState)

    async def _emit(event_type: str, payload: dict) -> None:
        if emit is not None:
            await emit(event_type, payload)

    async def run_triage(state: IncidentState) -> dict:
        result = await triage_node(state, db)
        await _emit(
            "triage_completed",
            {
                "runbooks": [
                    {"title": r["title"], "category": r["category"], "rrf_score": r["rrf_score"]}
                    for r in result.get("relevant_runbooks", [])
                ]
            },
        )
        return result

    async def run_hypothesis(state: IncidentState) -> dict:
        result = await hypothesis_node(state, db)
        await _emit(
            "hypotheses_proposed",
            {"hypotheses": result.get("hypotheses", [])},
        )
        return result

    async def run_investigator(state: IncidentState) -> dict:
        result = await investigator_node(state, db)
        tool_history = result.get("tool_history", [])
        if tool_history:
            await _emit("tool_executed", tool_history[-1])
        return result

    async def run_synthesizer(state: IncidentState) -> dict:
        result = await synthesizer_node(state, db)
        await _emit(
            "synthesizer_completed",
            {
                "root_cause_conclusion": result.get("root_cause_conclusion"),
                "hypotheses": result.get("hypotheses", []),
            },
        )
        return result

    workflow.add_node("triage", run_triage)
    workflow.add_node("hypothesis", run_hypothesis)
    workflow.add_node("investigator", run_investigator)
    workflow.add_node("synthesizer", run_synthesizer)

    workflow.add_edge(START, "triage")
    workflow.add_edge("triage", "hypothesis")
    workflow.add_edge("hypothesis", "investigator")

    def route_investigation(state: IncidentState) -> str:
        tools_run = len(state.get("tool_history", []))
        iterations = state.get("iteration_count", 0)
        max_tools = state.get("max_iterations", 3)
        early_stop = tools_run >= 2 and bool(state.get("ready_to_conclude", False))
        if early_stop or tools_run >= max_tools or iterations >= 7:
            logger.info(
                f"[Workflow] Routing to Synthesizer (Tools run: {tools_run}, Iterations: {iterations}, EarlyStop: {early_stop})"
            )
            return "synthesizer"
        logger.info(
            f"[Workflow] Continuing investigation (Tools run: {tools_run}/{max_tools})..."
        )
        return "investigator"

    workflow.add_conditional_edges(
        "investigator",
        route_investigation,
        {
            "investigator": "investigator",
            "synthesizer": "synthesizer",
        },
    )

    workflow.add_edge("synthesizer", END)

    return workflow.compile()


async def run_investigation(run_id: UUID, incident_id: UUID, db_session_factory):
    """Execute the LangGraph investigation for a given run and stream events over SSE."""
    async for session in db_session_factory():
        event_queue.register_queue(run_id)

        async def _emit(event_type: str, payload: dict) -> None:
            await event_queue.emit_event(run_id, event_type, payload)

        try:
            incident = await session.get(models.Incident, incident_id)
            if not incident:
                err_msg = f"Incident {incident_id} not found for run {run_id}"
                logger.error(err_msg)
                await session.execute(
                    update(models.InvestigationRun)
                    .where(models.InvestigationRun.id == run_id)
                    .values(
                        status="FAILED",
                        completed_at=datetime.now(timezone.utc),
                        graph_state={"error": err_msg},
                    )
                )
                await session.commit()
                await _emit("failed", {"run_id": str(run_id), "error": err_msg})
                return

            # Mark run as RUNNING and incident as INVESTIGATING
            await session.execute(
                update(models.InvestigationRun)
                .where(models.InvestigationRun.id == run_id)
                .values(status="RUNNING")
            )
            await session.execute(
                update(models.Incident)
                .where(models.Incident.id == incident_id)
                .values(status="INVESTIGATING")
            )
            await session.commit()

            # Emit started event if not already emitted by the HTTP endpoint
            history = event_queue.get_history(run_id)
            has_started = any(ev.get("type") == "started" for ev in history)
            if not has_started:
                await _emit(
                    "started",
                    {
                        "run_id": str(run_id),
                        "incident_id": str(incident_id),
                        "service_name": incident.service_name,
                        "title": incident.title,
                    },
                )

            graph = build_investigation_graph(db=session, emit=_emit)

            initial_state: IncidentState = {
                "run_id": str(run_id),
                "incident_id": str(incident_id),
                "alert_title": incident.title,
                "raw_alert_payload": incident.raw_alert_payload,
                "service_name": incident.service_name,
                "relevant_runbooks": [],
                "hypotheses": [],
                "evidence_items": [],
                "tool_history": [],
                "iteration_count": 0,
                "max_iterations": 3,
                "ready_to_conclude": False,
                "investigation_status": "INVESTIGATING",
                "root_cause_conclusion": None,
                "final_postmortem": None,
            }

            final_state = await graph.ainvoke(initial_state)
            completed_at = datetime.now(timezone.utc)

            await session.execute(
                update(models.InvestigationRun)
                .where(models.InvestigationRun.id == run_id)
                .values(
                    status="COMPLETED",
                    completed_at=completed_at,
                    graph_state=final_state,
                    root_cause_conclusion=final_state.get("root_cause_conclusion"),
                    final_summary=final_state.get("final_postmortem"),
                )
            )
            await session.execute(
                update(models.Incident)
                .where(models.Incident.id == incident_id)
                .values(status="RESOLVED", resolved_at=completed_at)
            )
            await session.commit()

            await _emit(
                "completed",
                {
                    "run_id": str(run_id),
                    "root_cause_conclusion": final_state.get("root_cause_conclusion"),
                    "final_postmortem": final_state.get("final_postmortem"),
                    "hypotheses": final_state.get("hypotheses", []),
                    "tool_history": final_state.get("tool_history", []),
                    "evidence_items": final_state.get("evidence_items", []),
                    "state": final_state,
                },
            )
        except Exception as exc:  # pragma: no cover – defensive
            logger.exception("Investigation run %s failed", run_id)
            await session.rollback()
            await session.execute(
                update(models.InvestigationRun)
                .where(models.InvestigationRun.id == run_id)
                .values(
                    status="FAILED",
                    completed_at=datetime.now(timezone.utc),
                    graph_state={"error": str(exc)},
                )
            )
            await session.execute(
                update(models.Incident)
                .where(models.Incident.id == incident_id)
                .values(status="OPEN")
            )
            await session.commit()
            await _emit("failed", {"run_id": str(run_id), "error": str(exc)})
        finally:
            event_queue.close_queue(run_id)
        break
