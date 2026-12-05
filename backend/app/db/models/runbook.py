import uuid
from datetime import datetime
from sqlalchemy import String, Text, DateTime, func, Index
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy import JSON
# from pgvector.sqlalchemy import Vector  # Disabled for SQLite

from app.core.database import Base
from app.core.config import settings

class Runbook(Base):
    """
    Knowledge base document (runbook, architecture doc, or past postmortem).
    Contains both:
    1. A 768-dimensional vector embedding for semantic search.
    2. A PostgreSQL TSVECTOR for lexical keyword search (BM25 equivalent).
    """
    __tablename__ = "runbooks"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(50), nullable=False, default="RUNBOOK") # RUNBOOK, ARCHITECTURE, POSTMORTEM
    service_name: Mapped[str] = mapped_column(String(100), nullable=True, index=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    
    # Metadata (e.g. author, tags, revision)
    doc_metadata: Mapped[dict] = mapped_column(JSON, nullable=True, default=dict)

    # 1. Dense Semantic Search: 768-dim Vector embedding
    # embedding: Mapped[list[float]] = mapped_column(Vector(settings.EMBEDDING_DIMENSIONS), nullable=True)  # Disabled for SQLite

    # 2. Sparse Lexical Search: Postgres Full-Text Search Vector
    # search_vector: Mapped[str] = mapped_column(TSVECTOR, nullable=True)  # Disabled for SQLite

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = ()  # Disabled Postgres‑specific indexes for SQLite
