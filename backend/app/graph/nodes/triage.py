import logging
from sqlalchemy.ext.asyncio import AsyncSession
from app.graph.state import IncidentState
from app.rag.hybrid_retriever import hybrid_retriever

logger = logging.getLogger(__name__)

async def triage_node(state: IncidentState, db: AsyncSession) -> dict:
    """
    Node 1: Triage Alert & Retrieve Knowledge.
    Queries the Hybrid RAG engine to find the most relevant SRE runbooks and postmortems.
    """
    query = f"{state['alert_title']}\n{state['raw_alert_payload']}"
    service = state.get("service_name")
    
    logger.info(f"[TriageNode] Searching Hybrid RAG for service: '{service}'...")
    
    # Run Hybrid Search (vector + keyword + RRF)
    docs = await hybrid_retriever.search(
        db=db,
        query=query,
        top_k=2,
        service_filter=service
    )
    
    retrieved_runbooks = []
    for d in docs:
        retrieved_runbooks.append({
            "id": str(d.id),
            "title": d.title,
            "category": d.category,
            "rrf_score": d.rrf_score,
            "content": d.content
        })
        logger.info(f"[TriageNode] Found matching runbook: '{d.title}' (RRF: {d.rrf_score})")

    return {
        "relevant_runbooks": retrieved_runbooks,
        "investigation_status": "INVESTIGATING",
        "iteration_count": state.get("iteration_count", 0) + 1
    }
