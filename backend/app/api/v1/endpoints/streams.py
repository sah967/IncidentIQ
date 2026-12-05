import asyncio
import json
import uuid
from typing import AsyncGenerator

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from ....core import database
from ....db import models
from ....graph import event_queue

router = APIRouter(prefix="/incidents", tags=["streams"])


async def _get_db():
    async for session in database.get_async_session():
        yield session


@router.get("/{run_id}/stream")
async def stream_run_events(run_id: uuid.UUID, db: AsyncSession = Depends(_get_db)):
    """Server-Sent Events endpoint for a specific investigation run.
    Clients receive JSON events representing progress of the LangGraph workflow.
    """
    run = await db.get(models.InvestigationRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Investigation run not found")

    run_status = run.status
    run_state = run.graph_state if isinstance(run.graph_state, dict) else {}
    run_root_cause = run.root_cause_conclusion
    run_final_summary = run.final_summary

    history, sub_queue, already_closed = event_queue.subscribe(run_id)

    async def event_generator() -> AsyncGenerator[dict, None]:
        try:
            # 1. Replay any buffered events from the active/recent channel
            for past_event in history:
                yield {"data": json.dumps(past_event)}

            # 2. Stream live events if the run is still active in memory
            if sub_queue is not None:
                while True:
                    event = await sub_queue.get()
                    if event is None:
                        break
                    yield {"data": json.dumps(event)}
                return

            # 3. If channel already closed after replaying history, we're done
            if already_closed:
                return

            # 4. Fallback for runs completed/failed before this server process or after eviction
            if run_status == "COMPLETED":
                completed_payload = {
                    "run_id": str(run_id),
                    "root_cause_conclusion": run_root_cause or run_state.get("root_cause_conclusion"),
                    "final_postmortem": run_final_summary or run_state.get("final_postmortem"),
                    "hypotheses": run_state.get("hypotheses", []),
                    "tool_history": run_state.get("tool_history", []),
                    "evidence_items": run_state.get("evidence_items", []),
                    "state": run_state,
                }
                yield {"data": json.dumps({"type": "completed", "payload": completed_payload})}
            elif run_status == "FAILED":
                err = run_state.get("error", "Investigation failed")
                yield {"data": json.dumps({"type": "failed", "payload": {"run_id": str(run_id), "error": err}})}
            else:
                yield {
                    "data": json.dumps(
                        {
                            "type": "failed",
                            "payload": {
                                "run_id": str(run_id),
                                "error": "Investigation stream is no longer active (server may have restarted).",
                            },
                        }
                    )
                }
        except asyncio.CancelledError:
            raise
        finally:
            if sub_queue is not None:
                event_queue.unsubscribe(run_id, sub_queue)

    return EventSourceResponse(event_generator())
