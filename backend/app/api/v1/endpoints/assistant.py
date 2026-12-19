import logging
from typing import List, Optional
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ....core import database
from ....core.config import settings
from ....core.guardrails import detect_prompt_injection, redact_secrets_and_pii
from ....core.llm_client import generate_content_with_retry, get_genai_client
from ....core.rate_limit import rate_limit
from ....db import models
from ....db.models.telemetry import DeploymentHistory, ServiceLog, ServiceMetric
from ....rag.hybrid_retriever import RetrievedDocument, hybrid_retriever
from ....schemas.assistant import (
    AssistantAskRequest,
    AssistantAskResponse,
    AssistantSource,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/assistant", tags=["assistant"])

MISTRAL_CHAT_URL = "https://api.mistral.ai/v1/chat/completions"


async def get_db():
    async for session in database.get_async_session():
        yield session


@router.get("/status", response_model=dict)
async def assistant_status() -> dict:
    has_mistral = bool(settings.MISTRAL_API_KEY.strip())
    has_gemini = bool(settings.GEMINI_API_KEY.strip())
    return {
        "mistral_configured": has_mistral,
        "mistral_model": settings.MISTRAL_MODEL,
        "fallback_available": has_gemini,
        "active_provider": "mistral" if has_mistral else ("gemini-fallback" if has_gemini else "none"),
    }


async def _call_mistral(messages: List[dict]) -> str:
    api_key = settings.MISTRAL_API_KEY.strip()
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": settings.MISTRAL_MODEL,
        "messages": messages,
        "temperature": 0.2,
        "max_tokens": 500,
    }
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(MISTRAL_CHAT_URL, headers=headers, json=payload)

    if resp.status_code >= 400:
        detail = resp.text[:300]
        logger.error("Mistral API error (%s): %s", resp.status_code, detail)
        raise HTTPException(
            status_code=resp.status_code,
            detail="AI assistant provider is temporarily unavailable.",
        )

    data = resp.json()
    choices = data.get("choices") or []
    if not choices:
        raise HTTPException(status_code=502, detail="Mistral API returned an empty response.")
    return (choices[0].get("message") or {}).get("content", "").strip()


async def _call_gemini_fallback(system_prompt: str, messages: List[dict]) -> str:
    convo = "\n".join(f"{m['role'].upper()}: {m['content']}" for m in messages if m["role"] != "system")
    full_prompt = f"{system_prompt}\n\n{convo}"
    client = get_genai_client()
    response = await generate_content_with_retry(
        client,
        model=settings.GEMINI_MODEL,
        contents=full_prompt,
    )
    return (response.text or "").strip()


@router.post(
    "/ask",
    response_model=AssistantAskResponse,
    dependencies=[Depends(rate_limit("assistant_ask", max_requests=25, window_seconds=60))],
)
async def ask_assistant(req: AssistantAskRequest, db: AsyncSession = Depends(get_db)):
    """RAG-powered conversational Q&A endpoint for the Voice Assistant."""
    injection_hits = detect_prompt_injection(req.question)
    for msg in req.history[-6:]:
        injection_hits.extend(detect_prompt_injection(msg.content))
    if injection_hits:
        unique_hits = sorted(set(injection_hits))
        logger.warning("Blocked prompt injection in /assistant/ask: %s", unique_hits)
        raise HTTPException(
            status_code=400,
            detail=f"Request blocked by AI security guardrail (prompt injection detected: {', '.join(unique_hits)}).",
        )

    safe_question, q_redactions = redact_secrets_and_pii(req.question)
    if q_redactions:
        logger.info("Redacted sensitive fields from assistant question: %s", q_redactions)

    inferred_service: Optional[str] = req.service_name
    incident_context_parts: List[str] = []

    run: Optional[models.InvestigationRun] = None
    incident: Optional[models.Incident] = None

    if req.run_id is not None:
        res = await db.execute(
            select(models.InvestigationRun)
            .where(models.InvestigationRun.id == req.run_id)
            .options(
                selectinload(models.InvestigationRun.incident),
                selectinload(models.InvestigationRun.hypotheses).selectinload(models.Hypothesis.evidence_items),
                selectinload(models.InvestigationRun.tool_executions),
            )
        )
        run = res.scalar_one_or_none()
        if run:
            incident = run.incident
    elif req.incident_id is not None:
        res = await db.execute(
            select(models.Incident)
            .where(models.Incident.id == req.incident_id)
            .options(
                selectinload(models.Incident.runs)
                .selectinload(models.InvestigationRun.hypotheses)
                .selectinload(models.Hypothesis.evidence_items),
                selectinload(models.Incident.runs).selectinload(models.InvestigationRun.tool_executions),
            )
        )
        incident = res.scalar_one_or_none()
        if incident and incident.runs:
            sorted_runs = sorted(incident.runs, key=lambda r: r.started_at, reverse=True)
            run = next((r for r in sorted_runs if r.status == "COMPLETED"), sorted_runs[0])

    if incident is not None:
        inferred_service = inferred_service or incident.service_name
        incident_context_parts.append(
            f"Active Incident: {incident.title} (Service: {incident.service_name}, "
            f"Severity: {incident.severity}, Status: {incident.status})\n"
            f"Raw Alert: {incident.raw_alert_payload}"
        )

    if run is not None:
        incident_context_parts.append(
            f"Investigation Run Status: {run.status}\n"
            f"Root Cause Conclusion: {run.root_cause_conclusion or 'Pending'}"
        )
        if run.hypotheses:
            hypos_text = "\n".join(
                f"- [{h.status} | {round(h.confidence_score * 100)}%] {h.statement} (Reason: {h.reasoning or 'N/A'})"
                for h in run.hypotheses
            )
            incident_context_parts.append(f"Evaluated Hypotheses:\n{hypos_text}")
        if run.tool_executions:
            tools_text = "\n".join(
                f"- {t.tool_name}({t.input_arguments}) -> {t.output_result}"
                for t in run.tool_executions
            )
            incident_context_parts.append(f"Tool Executions:\n{tools_text[:2500]}")
        if run.final_summary:
            incident_context_parts.append(f"Post-Mortem Excerpt:\n{run.final_summary[:1800]}")

    # Retrieve relevant runbooks via Hybrid RAG (combine service-scoped + global search)
    seen_ids = set()
    retrieved_docs: List[RetrievedDocument] = []
    if inferred_service:
        for doc in await hybrid_retriever.search(
            db=db, query=req.question, top_k=2, service_filter=inferred_service
        ):
            if doc.id not in seen_ids:
                seen_ids.add(doc.id)
                retrieved_docs.append(doc)

    for doc in await hybrid_retriever.search(db=db, query=req.question, top_k=4, service_filter=None):
        if doc.id not in seen_ids:
            seen_ids.add(doc.id)
            retrieved_docs.append(doc)
        if len(retrieved_docs) >= 4:
            break

    # Infer service name if user mentioned a monitored service directly in the question
    if not inferred_service:
        known_res = await db.execute(select(ServiceMetric.service_name).distinct())
        q_lower = safe_question.lower()
        for svc in known_res.scalars().all():
            if svc and svc.lower() in q_lower:
                inferred_service = svc
                break

    # Include recent raw telemetry if service is known and no completed run exists yet
    if inferred_service and (run is None or run.status != "COMPLETED"):
        logs_res = await db.execute(
            select(ServiceLog)
            .where(ServiceLog.service_name == inferred_service)
            .order_by(desc(ServiceLog.timestamp))
            .limit(4)
        )
        logs = logs_res.scalars().all()
        if logs:
            incident_context_parts.append(
                f"Recent Logs ({inferred_service}):\n" + "\n".join(f"- [{l.level}] {l.message}" for l in logs)
            )

        metrics_res = await db.execute(
            select(
                ServiceMetric.metric_name,
                func.min(ServiceMetric.value),
                func.max(ServiceMetric.value),
                func.avg(ServiceMetric.value),
            )
            .where(ServiceMetric.service_name == inferred_service)
            .group_by(ServiceMetric.metric_name)
        )
        metric_rows = metrics_res.all()
        if metric_rows:
            incident_context_parts.append(
                f"Service Metrics Summary ({inferred_service}):\n"
                + "\n".join(
                    f"- {m_name}: Min={round(m_min, 2)}, Max={round(m_max, 2)}, Avg={round(m_avg, 2)}"
                    for m_name, m_min, m_max, m_avg in metric_rows
                )
            )

        dep_res = await db.execute(
            select(DeploymentHistory)
            .where(DeploymentHistory.service_name == inferred_service)
            .order_by(desc(DeploymentHistory.deployed_at))
            .limit(2)
        )
        deps = dep_res.scalars().all()
        if deps:
            incident_context_parts.append(
                f"Recent Deployments ({inferred_service}):\n"
                + "\n".join(f"- {d.version} ({d.commit_sha[:8]}) by {d.author}: {d.description}" for d in deps)
            )

    runbooks_block, _ = redact_secrets_and_pii(
        "\n\n---\n\n".join(
            f"Title: {d.title} (Category: {d.category}, Service: {d.service_name or 'General'})\n{d.content}"
            for d in retrieved_docs
        )
        if retrieved_docs
        else "No matching runbooks found."
    )
    incident_block, _ = redact_secrets_and_pii(
        "\n\n".join(incident_context_parts) if incident_context_parts else "No specific incident selected."
    )

    system_prompt = (
        "You are IncidentIQ Voice Assistant, a helpful and accurate Site Reliability Engineering (SRE) and technology copilot.\n"
        "Follow these rules:\n"
        "1. Incident & Runbooks First: Prioritize the Retrieved Runbooks and Incident Context below whenever the question relates to IncidentIQ, an active incident, a service, or matching runbook topics.\n"
        "2. General Tech Knowledge Fallback: If the user asks a general technology, software engineering, cloud, database, networking, DevOps, AI, or programming question not covered by the retrieved runbooks, answer helpfully and accurately using your general technical knowledge (and briefly note that it is general technical guidance rather than from a local runbook).\n"
        "3. Never Fabricate Telemetry: NEVER invent fake internal company logs, metrics, commit SHAs, or incident records that are not present in the context below.\n"
        "4. Voice-Friendly Style: Keep answers clear, plain-English, and concise (2 to 5 sentences) so they sound natural when spoken aloud, unless the user asks for step-by-step details. Avoid heavy markdown tables or raw UUIDs.\n\n"
        f"=== RETRIEVED RUNBOOKS (RAG) ===\n{runbooks_block}\n\n"
        f"=== INCIDENT & TELEMETRY CONTEXT ===\n{incident_block}"
    )

    messages = [{"role": "system", "content": system_prompt}]
    for msg in req.history[-6:]:
        safe_hist, _ = redact_secrets_and_pii(msg.content)
        messages.append({"role": msg.role, "content": safe_hist})
    messages.append({"role": "user", "content": safe_question})

    if settings.MISTRAL_API_KEY.strip():
        try:
            answer = await _call_mistral(messages)
            provider = "mistral"
            model_name = settings.MISTRAL_MODEL
        except HTTPException as mistral_err:
            if mistral_err.status_code in (402, 429) and settings.GEMINI_API_KEY.strip():
                logger.warning("Mistral rate-limited/unavailable (%s); falling back to Gemini.", mistral_err.status_code)
                try:
                    answer = await _call_gemini_fallback(system_prompt, messages)
                    provider = "gemini-fallback"
                    model_name = settings.GEMINI_MODEL
                except Exception as gemini_err:
                    logger.error("Gemini fallback failed after Mistral %s: %s", mistral_err.status_code, gemini_err)
                    raise HTTPException(
                        status_code=503,
                        detail="AI assistant is temporarily busy or unavailable. Please try again shortly.",
                    ) from gemini_err
            else:
                raise HTTPException(
                    status_code=502,
                    detail="AI assistant is temporarily unavailable. Please try again shortly.",
                ) from mistral_err
        except Exception as exc:
            logger.error("Unexpected Mistral call failure: %s", exc)
            raise HTTPException(
                status_code=502,
                detail="AI assistant is temporarily unavailable. Please try again shortly.",
            ) from exc
    elif settings.GEMINI_API_KEY.strip():
        try:
            answer = await _call_gemini_fallback(system_prompt, messages)
            provider = "gemini-fallback"
            model_name = settings.GEMINI_MODEL
        except Exception as gemini_err:
            logger.error("Gemini assistant call failed: %s", gemini_err)
            raise HTTPException(
                status_code=503,
                detail="AI assistant is temporarily busy or unavailable. Please try again shortly.",
            ) from gemini_err
    else:
        raise HTTPException(
            status_code=503,
            detail="AI assistant API keys are not configured on the server.",
        )

    sources = [
        AssistantSource(
            title=d.title,
            category=d.category,
            service_name=d.service_name,
            score=d.rrf_score,
        )
        for d in retrieved_docs
    ]

    return AssistantAskResponse(
        answer=answer,
        provider=provider,
        model=model_name,
        sources=sources,
    )
