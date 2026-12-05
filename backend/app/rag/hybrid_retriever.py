import re
import uuid
from typing import List, Dict, Any, Optional
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text, select, func

from app.db.models.runbook import Runbook
from app.rag.embeddings import embedding_service


class RetrievedDocument(BaseModel):
    id: uuid.UUID
    title: str
    category: str
    service_name: Optional[str]
    content: str
    rrf_score: float
    semantic_rank: Optional[int] = None
    keyword_rank: Optional[int] = None
    metadata: Dict[str, Any] = {}


class HybridRetriever:
    """Hybrid search combining dense vector (pgvector) and full-text keyword search.

    Gracefully falls back to SQLite-compatible lexical scoring when the database
    backend does not expose PostgreSQL ``embedding`` or ``search_vector`` columns.
    """

    def __init__(self, rrf_k: int = 60):
        # rrf_k is the smoothing constant (standard is 60 as established by Cormack et al.)
        self.rrf_k = rrf_k

    async def add_document(
        self,
        db: AsyncSession,
        title: str,
        content: str,
        category: str = "RUNBOOK",
        service_name: Optional[str] = None,
        doc_metadata: Optional[Dict[str, Any]] = None,
    ) -> Runbook:
        """Ingest a runbook/postmortem document into the knowledge base."""
        has_embedding = hasattr(Runbook, "embedding")
        has_search_vector = hasattr(Runbook, "search_vector")

        kwargs: Dict[str, Any] = {
            "title": title,
            "category": category,
            "service_name": service_name,
            "content": content,
            "doc_metadata": doc_metadata or {},
        }
        if has_embedding:
            text_for_embedding = f"{title}\n\n{content}"
            kwargs["embedding"] = await embedding_service.get_embedding(text_for_embedding)

        runbook = Runbook(**kwargs)
        db.add(runbook)
        await db.flush()

        # Update search_vector using Postgres to_tsvector when supported
        if has_search_vector:
            bind = db.get_bind()
            if bind is not None and bind.dialect.name == "postgresql":
                await db.execute(
                    text(
                        "UPDATE runbooks "
                        "SET search_vector = to_tsvector('english', coalesce(title, '') || ' ' || coalesce(content, '')) "
                        "WHERE id = :id"
                    ),
                    {"id": runbook.id},
                )

        await db.commit()
        await db.refresh(runbook)
        return runbook

    @staticmethod
    def _tokenize(text_value: str) -> set[str]:
        return {tok for tok in re.findall(r"[a-z0-9_]{2,}", text_value.lower())}

    async def _sqlite_lexical_fallback(
        self,
        db: AsyncSession,
        query: str,
        limit: int,
        service_filter: Optional[str] = None,
    ) -> List[Runbook]:
        """Rank runbooks by keyword overlap and service match when Postgres FTS/pgvector are disabled."""
        stmt = select(Runbook)
        if service_filter:
            stmt = stmt.where(Runbook.service_name == service_filter)
        res = await db.execute(stmt)
        candidates = list(res.scalars().all())

        # If no runbooks match the exact service filter, search across all runbooks
        if not candidates and service_filter:
            res = await db.execute(select(Runbook))
            candidates = list(res.scalars().all())

        query_tokens = self._tokenize(query)
        scored: List[tuple[float, Runbook]] = []
        for doc in candidates:
            tags_text = " ".join((doc.doc_metadata or {}).get("tags", []))
            title_tokens = self._tokenize(doc.title)
            tag_tokens = self._tokenize(tags_text)
            service_tokens = self._tokenize(doc.service_name or "")
            body_tokens = self._tokenize(doc.content)

            overlap_score = (
                len(query_tokens & title_tokens) * 2.5
                + len(query_tokens & tag_tokens) * 2.0
                + len(query_tokens & service_tokens) * 2.0
                + len(query_tokens & body_tokens) * 1.0
            )
            service_bonus = 2.5 if service_filter and doc.service_name == service_filter else 0.0
            if overlap_score == 0 and service_bonus == 0:
                continue
            arch_bonus = 0.25 if doc.category == "ARCHITECTURE" else 0.0
            scored.append((overlap_score + service_bonus + arch_bonus, doc))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [doc for _, doc in scored[:limit]]

    async def search(
        self,
        db: AsyncSession,
        query: str,
        top_k: int = 4,
        service_filter: Optional[str] = None,
    ) -> List[RetrievedDocument]:
        """Execute hybrid search (pgvector + Postgres FTS, or SQLite lexical fallback)."""
        limit_candidates = top_k * 3
        has_embedding = hasattr(Runbook, "embedding")
        has_search_vector = hasattr(Runbook, "search_vector")

        semantic_docs: List[Runbook] = []
        if has_embedding:
            query_vector = await embedding_service.get_embedding(query)
            semantic_stmt = select(Runbook).where(Runbook.embedding.isnot(None))
            if service_filter:
                semantic_stmt = semantic_stmt.where(Runbook.service_name == service_filter)
            order_clause = getattr(Runbook.embedding, "cosine_distance", None)
            if order_clause:
                semantic_stmt = semantic_stmt.order_by(order_clause(query_vector))
            else:
                semantic_stmt = semantic_stmt.order_by(Runbook.id)
            semantic_stmt = semantic_stmt.limit(limit_candidates)
            semantic_res = await db.execute(semantic_stmt)
            semantic_docs = list(semantic_res.scalars().all())

        keyword_docs: List[Runbook] = []
        if has_search_vector:
            keyword_stmt = select(Runbook).where(
                Runbook.search_vector.op("@@")(func.plainto_tsquery("english", query))
            )
            if service_filter:
                keyword_stmt = keyword_stmt.where(Runbook.service_name == service_filter)
            keyword_stmt = keyword_stmt.order_by(
                func.ts_rank_cd(Runbook.search_vector, func.plainto_tsquery("english", query)).desc()
            ).limit(limit_candidates)
            keyword_res = await db.execute(keyword_stmt)
            keyword_docs = list(keyword_res.scalars().all())
        elif not has_embedding:
            keyword_docs = await self._sqlite_lexical_fallback(
                db=db,
                query=query,
                limit=limit_candidates,
                service_filter=service_filter,
            )

        # Reciprocal Rank Fusion (RRF)
        scores: Dict[uuid.UUID, float] = {}
        doc_store: Dict[uuid.UUID, Runbook] = {}
        sem_ranks: Dict[uuid.UUID, int] = {}
        kw_ranks: Dict[uuid.UUID, int] = {}

        for rank, doc in enumerate(semantic_docs, start=1):
            doc_store[doc.id] = doc
            sem_ranks[doc.id] = rank
            scores[doc.id] = scores.get(doc.id, 0.0) + (1.0 / (self.rrf_k + rank))

        for rank, doc in enumerate(keyword_docs, start=1):
            doc_store[doc.id] = doc
            kw_ranks[doc.id] = rank
            scores[doc.id] = scores.get(doc.id, 0.0) + (1.0 / (self.rrf_k + rank))

        sorted_ids = sorted(scores.keys(), key=lambda d_id: scores[d_id], reverse=True)[:top_k]
        results: List[RetrievedDocument] = []
        for d_id in sorted_ids:
            doc = doc_store[d_id]
            results.append(
                RetrievedDocument(
                    id=doc.id,
                    title=doc.title,
                    category=doc.category,
                    service_name=doc.service_name,
                    content=doc.content,
                    rrf_score=round(scores[d_id], 5),
                    semantic_rank=sem_ranks.get(d_id),
                    keyword_rank=kw_ranks.get(d_id),
                    metadata=doc.doc_metadata or {},
                )
            )
        return results


# Single shared instance used by the graph nodes
hybrid_retriever = HybridRetriever(rrf_k=60)
