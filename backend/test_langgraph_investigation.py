import asyncio
import sys
import uuid
from pathlib import Path
backend_dir = Path(__file__).resolve().parent
sys.path.insert(0, str(backend_dir))

from app.core.database import AsyncSessionLocal
from app.db.models.incident import Incident, InvestigationRun, Hypothesis, EvidenceItem, ToolExecution
from app.graph.workflow import build_investigation_graph
from app.graph.state import IncidentState
from sqlalchemy import select

async def run_live_investigation():
    print("=================================================================")
    print("     INCIDENTIQ: LIVE LANGGRAPH INVESTIGATION WORKFLOW TEST      ")
    print("=================================================================")

    async with AsyncSessionLocal() as session:
        # 1. Fetch our canonical incident
        result = await session.execute(
            select(Incident).where(Incident.service_name == "payment-service").limit(1)
        )
        incident = result.scalar_one_or_none()
        if not incident:
            print("ERROR: Canonical incident not found. Please run seed_telemetry.py first.")
            return

        # 2. Create a new InvestigationRun
        run = InvestigationRun(
            incident_id=incident.id,
            status="RUNNING"
        )
        session.add(run)
        await session.commit()
        await session.refresh(run)

        print(f"\n[Incident Loaded]: {incident.title}")
        print(f"[Service]:         {incident.service_name}")
        print(f"[Run ID]:          {run.id}\n")

        # 3. Construct Initial Graph State
        initial_state: IncidentState = {
            "incident_id": str(incident.id),
            "run_id": str(run.id),
            "service_name": incident.service_name,
            "alert_title": incident.title,
            "raw_alert_payload": incident.raw_alert_payload,
            "relevant_runbooks": [],
            "hypotheses": [],
            "evidence_items": [],
            "tool_history": [],
            "iteration_count": 0,
            "max_iterations": 3, # Run 3 diagnostic tool passes
            "investigation_status": "INVESTIGATING",
            "root_cause_conclusion": None,
            "final_postmortem": None
        }

        # 4. Compile LangGraph workflow
        print("Compiling LangGraph State Machine...")
        graph = build_investigation_graph(db=session)

        # 5. Execute Graph
        print("\n>>> STARTING INVESTIGATION GRAPH EXECUTION <<<\n")
        final_state = await graph.ainvoke(initial_state)

        # 6. Display Investigation Trace & Findings
        print("\n=================================================================")
        print("                 INVESTIGATION RESULTS & SUMMARY                 ")
        print("=================================================================")
        print(f"\nStatus: {final_state['investigation_status']}")
        print(f"Total Iterations: {final_state['iteration_count']}")
        
        print("\n--- 1. HYPOTHESES EVALUATION ---")
        for h in final_state["hypotheses"]:
            print(f"[{h['status']}] (Confidence: {h['confidence_score']:.2f})")
            print(f"  Statement: {h['statement']}")
            print(f"  Reasoning: {h['reasoning']}\n")

        print("--- 2. DIAGNOSTIC TOOLS EXECUTED ---")
        for idx, t in enumerate(final_state["tool_history"], start=1):
            print(f"Pass #{idx}: Tool '{t['tool_name']}' ({t['duration_ms']}ms)")
            print(f"  Arguments: {t['arguments']}")
            print(f"  Summary:   {t['summary']}\n")

        print("--- 3. EVIDENCE ITEMS GATHERED ---")
        for idx, e in enumerate(final_state["evidence_items"], start=1):
            print(f"Evidence #{idx} [{e['evidence_type']}] (Supports: {e['supports_hypothesis']})")
            print(f"  {e['content']}\n")

        print("--- 4. ROOT CAUSE CONCLUSION ---")
        print(f"{final_state['root_cause_conclusion']}\n")

        print("--- 5. GENERATED POST-MORTEM REPORT (MARKDOWN PREVIEW) ---")
        preview = final_state['final_postmortem'][:600] if final_state['final_postmortem'] else "None"
        print(f"{preview}...\n")

if __name__ == "__main__":
    asyncio.run(run_live_investigation())
