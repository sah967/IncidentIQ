import logging
from fastapi import APIRouter, Depends, HTTPException, Response, status, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from typing import List
from uuid import UUID

from ....db import models
from ....schemas.incident import (
    IncidentCreate,
    IncidentResponse,
    IncidentDetailResponse,
    InvestigationRunResponse,
)
from ....core import database
from ....core.guardrails import detect_prompt_injection, redact_secrets_and_pii
from ....core.rate_limit import rate_limit
from ....core.security import require_admin_key
from app.graph import event_queue
from app.graph.workflow import run_investigation

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/incidents", tags=["incidents"])


async def get_db():
    async for session in database.get_async_session():
        yield session


def _build_incident_summary(inc: models.Incident) -> IncidentResponse:
    sorted_runs = sorted(
        inc.runs or [],
        key=lambda r: (r.completed_at or r.started_at),
        reverse=True,
    )
    # Prefer the most recent completed/running run over stale empty runs if available
    latest_run = next((r for r in sorted_runs if r.status == "COMPLETED"), None) or (
        sorted_runs[0] if sorted_runs else None
    )
    resp = IncidentResponse.model_validate(inc)
    resp.run_count = len(sorted_runs)
    if latest_run is not None:
        resp.latest_run_id = latest_run.id
        resp.latest_run_status = latest_run.status
    return resp


@router.post(
    "/",
    response_model=IncidentResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit("incidents_create", max_requests=15, window_seconds=60))],
)
async def create_incident(incident: IncidentCreate, db: AsyncSession = Depends(get_db)):
    hits = sorted(
        set(
            detect_prompt_injection(incident.title)
            + detect_prompt_injection(incident.service_name)
            + detect_prompt_injection(incident.raw_alert_payload)
        )
    )
    if hits:
        logger.warning("Blocked prompt injection in POST /incidents/: %s", hits)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Incident creation blocked by AI security guardrail "
                f"(prompt injection detected: {', '.join(hits)})."
            ),
        )

    safe_title, title_redactions = redact_secrets_and_pii(incident.title.strip())
    safe_payload, payload_redactions = redact_secrets_and_pii(incident.raw_alert_payload.strip())
    if title_redactions or payload_redactions:
        logger.info(
            "Redacted sensitive fields in POST /incidents/: %s",
            sorted(set(title_redactions + payload_redactions)),
        )

    db_incident = models.Incident(
        title=safe_title,
        service_name=incident.service_name.strip(),
        severity=incident.severity,
        raw_alert_payload=safe_payload,
    )
    db.add(db_incident)
    await db.commit()
    await db.refresh(db_incident)
    return IncidentResponse.model_validate(db_incident)


@router.get("/", response_model=List[IncidentResponse])
async def list_incidents(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(models.Incident)
        .options(selectinload(models.Incident.runs))
        .order_by(models.Incident.created_at.desc())
    )
    incidents = result.scalars().all()
    return [_build_incident_summary(i) for i in incidents]


@router.get("/runs/{run_id}", response_model=InvestigationRunResponse)
async def get_investigation_run(run_id: UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(models.InvestigationRun)
        .where(models.InvestigationRun.id == run_id)
        .options(
            selectinload(models.InvestigationRun.hypotheses).selectinload(models.Hypothesis.evidence_items),
            selectinload(models.InvestigationRun.tool_executions),
        )
    )
    run = result.scalar_one_or_none()
    if not run:
        raise HTTPException(status_code=404, detail="Investigation run not found")
    return InvestigationRunResponse.model_validate(run)


@router.get("/{incident_id}", response_model=IncidentDetailResponse)
async def get_incident(incident_id: UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(models.Incident)
        .where(models.Incident.id == incident_id)
        .options(
            selectinload(models.Incident.runs)
            .selectinload(models.InvestigationRun.hypotheses)
            .selectinload(models.Hypothesis.evidence_items),
            selectinload(models.Incident.runs).selectinload(models.InvestigationRun.tool_executions),
        )
    )
    incident = result.scalar_one_or_none()
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    detail = IncidentDetailResponse.model_validate(incident)
    detail.runs.sort(key=lambda r: r.started_at, reverse=True)
    detail.run_count = len(detail.runs)
    latest_completed = next((r for r in detail.runs if r.status == "COMPLETED"), None)
    latest = latest_completed or (detail.runs[0] if detail.runs else None)
    if latest is not None:
        detail.latest_run_id = latest.id
        detail.latest_run_status = latest.status
    return detail


@router.post(
    "/{incident_id}/investigate",
    response_model=dict,
    dependencies=[Depends(rate_limit("investigate", max_requests=10, window_seconds=60))],
)
async def start_investigation(
    incident_id: UUID,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    incident = await db.get(models.Incident, incident_id)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    # Guard against duplicate concurrent investigations on the same incident
    active_res = await db.execute(
        select(models.InvestigationRun)
        .where(
            models.InvestigationRun.incident_id == incident_id,
            models.InvestigationRun.status == "RUNNING",
        )
        .order_by(models.InvestigationRun.started_at.desc())
    )
    for existing_run in active_res.scalars().all():
        if event_queue.is_run_active(existing_run.id):
            return {
                "run_id": str(existing_run.id),
                "status": existing_run.status,
                "already_running": True,
            }

    # Create a new investigation run entry
    run = models.InvestigationRun(incident_id=incident_id, status="RUNNING")
    incident.status = "INVESTIGATING"
    db.add(run)
    await db.commit()
    await db.refresh(run)

    # Register SSE queue before returning so immediate SSE connections never race
    event_queue.register_queue(run.id)
    await event_queue.emit_event(
        run.id,
        "started",
        {
            "run_id": str(run.id),
            "incident_id": str(incident_id),
            "service_name": incident.service_name,
            "title": incident.title,
        },
    )

    background_tasks.add_task(
        run_investigation,
        run_id=run.id,
        incident_id=incident_id,
        db_session_factory=database.get_async_session,
    )
    return {"run_id": str(run.id), "status": run.status}


@router.delete(
    "/{incident_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_admin_key)],
)
async def delete_incident(incident_id: UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(models.Incident)
        .where(models.Incident.id == incident_id)
        .options(
            selectinload(models.Incident.runs)
            .selectinload(models.InvestigationRun.hypotheses)
            .selectinload(models.Hypothesis.evidence_items),
            selectinload(models.Incident.runs).selectinload(models.InvestigationRun.tool_executions),
        )
    )
    incident = result.scalar_one_or_none()
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    for run in incident.runs or []:
        event_queue.close_queue(run.id)

    await db.delete(incident)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
