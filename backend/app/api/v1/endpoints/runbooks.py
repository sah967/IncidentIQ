from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ....core import database
from ....core.guardrails import detect_prompt_injection, redact_secrets_and_pii
from ....core.security import is_admin_passcode_enabled, require_admin_key
from ....db.models.runbook import Runbook
from ....rag.hybrid_retriever import hybrid_retriever
from ....schemas.runbook import RunbookCreate, RunbookResponse

router = APIRouter(prefix="/runbooks", tags=["runbooks"])


async def get_db():
    async for session in database.get_async_session():
        yield session


@router.get("/admin-status", response_model=dict)
async def get_admin_status() -> dict:
    return {"passcode_required": is_admin_passcode_enabled()}


@router.post("/verify-admin", response_model=dict, dependencies=[Depends(require_admin_key)])
async def verify_admin_passcode() -> dict:
    return {"verified": True}


@router.get("/", response_model=List[RunbookResponse])
async def list_runbooks(
    q: Optional[str] = Query(default=None, description="Optional search query using Hybrid RAG"),
    category: Optional[str] = Query(default=None, description="Optional filter: RUNBOOK, ARCHITECTURE, POSTMORTEM"),
    db: AsyncSession = Depends(get_db),
):
    if q and q.strip():
        matches = await hybrid_retriever.search(db=db, query=q.strip(), top_k=20)
        matched_ids = [m.id for m in matches]
        if not matched_ids:
            return []
        res = await db.execute(select(Runbook).where(Runbook.id.in_(matched_ids)))
        by_id = {r.id: r for r in res.scalars().all()}
        ordered = [by_id[rid] for rid in matched_ids if rid in by_id]
        if category:
            ordered = [r for r in ordered if r.category == category.upper()]
        return [RunbookResponse.model_validate(r) for r in ordered]

    stmt = select(Runbook).order_by(Runbook.created_at.desc(), Runbook.title.asc())
    if category:
        stmt = stmt.where(Runbook.category == category.upper())
    res = await db.execute(stmt)
    return [RunbookResponse.model_validate(r) for r in res.scalars().all()]


@router.post(
    "/",
    response_model=RunbookResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin_key)],
)
async def create_runbook(payload: RunbookCreate, db: AsyncSession = Depends(get_db)):
    hits = sorted(
        set(detect_prompt_injection(payload.title) + detect_prompt_injection(payload.content))
    )
    if hits:
        raise HTTPException(
            status_code=400,
            detail=f"Runbook upload blocked by AI security guardrail (prompt injection detected: {', '.join(hits)}).",
        )

    safe_content, _ = redact_secrets_and_pii(payload.content.strip())
    clean_service = payload.service_name.strip() if payload.service_name and payload.service_name.strip() else None
    clean_tags = [t.strip().lower() for t in payload.tags if t.strip()]
    runbook = await hybrid_retriever.add_document(
        db=db,
        title=payload.title.strip(),
        content=safe_content,
        category=payload.category,
        service_name=clean_service,
        doc_metadata={"author": payload.author.strip() or "SRE Team", "tags": clean_tags},
    )
    return RunbookResponse.model_validate(runbook)


@router.delete(
    "/{runbook_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_admin_key)],
)
async def delete_runbook(runbook_id: UUID, db: AsyncSession = Depends(get_db)):
    runbook = await db.get(Runbook, runbook_id)
    if not runbook:
        raise HTTPException(status_code=404, detail="Runbook not found")
    await db.delete(runbook)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
