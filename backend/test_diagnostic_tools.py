import asyncio
import sys
import uuid
from pathlib import Path
backend_dir = Path(__file__).resolve().parent
sys.path.insert(0, str(backend_dir))

from app.core.database import AsyncSessionLocal
from app.tools import log_tool, metric_tool, deployment_tool
from app.db.models.incident import Incident, ToolExecution, InvestigationRun
from sqlalchemy import select

async def test_tools():
    async with AsyncSessionLocal() as session:
        # 1. Fetch our seeded incident
        result = await session.execute(
            select(Incident).where(Incident.service_name == "payment-service").limit(1)
        )
        incident = result.scalar_one()
        print(f"Testing against Incident: '{incident.title}' (ID: {incident.id})")

        # Create a test investigation run to test DB audit logging
        run = InvestigationRun(
            incident_id=incident.id,
            status="RUNNING"
        )
        session.add(run)
        await session.commit()
        await session.refresh(run)

        print("\n--- 1. Testing LogInspectionTool ---")
        log_res = await log_tool.execute(
            db=session,
            run_id=run.id,
            service_name="payment-service",
            level="ERROR"
        )
        print("Success:", log_res.success)
        print("Summary:", log_res.summary)
        print("Sample Log:", log_res.data["logs"][0]["message"])

        print("\n--- 2. Testing MetricInspectionTool ---")
        metric_res = await metric_tool.execute(
            db=session,
            run_id=run.id,
            service_name="payment-service",
            metric_name="active_db_connections"
        )
        print("Success:", metric_res.success)
        print("Summary:", metric_res.summary)
        print("Peak Value:", metric_res.data["max"])
        print("Anomaly Detected:", metric_res.data["anomaly_detected"])

        print("\n--- 3. Testing DeploymentDiffTool ---")
        dep_res = await deployment_tool.execute(
            db=session,
            run_id=run.id,
            service_name="payment-service"
        )
        print("Success:", dep_res.success)
        print("Summary:", dep_res.summary)
        print("Latest Commit Author:", dep_res.data["deployments"][0]["author"])

        print("\n--- 4. Verifying DB Audit Log in PostgreSQL ---")
        audit_res = await session.execute(
            select(ToolExecution).where(ToolExecution.run_id == run.id)
        )
        audits = audit_res.scalars().all()
        print(f"Audit Log Verified: {len(audits)} tool executions recorded in PostgreSQL!")
        for a in audits:
            print(f"  - Tool: {a.tool_name:<20} Status: {a.status} Duration: {a.duration_ms}ms")

if __name__ == "__main__":
    asyncio.run(test_tools())
