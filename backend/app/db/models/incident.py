import uuid
from datetime import datetime
from typing import List, Optional
from sqlalchemy import String, Text, DateTime, Float, Integer, Boolean, ForeignKey, func, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import JSONB

from app.core.database import Base

JSONType = JSON().with_variant(JSONB(), "postgresql")

class Incident(Base):
    """
    Primary incident entity triggered by an alert or human operator.
    """
    __tablename__ = "incidents"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    service_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="SEV2") # SEV1, SEV2, SEV3
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="OPEN")   # OPEN, INVESTIGATING, RESOLVED
    raw_alert_payload: Mapped[str] = mapped_column(Text, nullable=False)
    
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    runs: Mapped[List["InvestigationRun"]] = relationship("InvestigationRun", back_populates="incident", cascade="all, delete-orphan")


class InvestigationRun(Base):
    """
    Represents an execution of the LangGraph investigation workflow.
    An incident can have multiple runs if re-investigated.
    """
    __tablename__ = "investigation_runs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    incident_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="PENDING") # PENDING, RUNNING, COMPLETED, FAILED
    
    # Snapshot of the LangGraph state (allows resuming, debugging, and auditing)
    graph_state: Mapped[dict] = mapped_column(JSONType, nullable=True, default=dict)
    
    final_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    root_cause_conclusion: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    incident: Mapped["Incident"] = relationship("Incident", back_populates="runs")
    hypotheses: Mapped[List["Hypothesis"]] = relationship("Hypothesis", back_populates="run", cascade="all, delete-orphan")
    tool_executions: Mapped[List["ToolExecution"]] = relationship("ToolExecution", back_populates="run", cascade="all, delete-orphan")


class Hypothesis(Base):
    """
    A generated explanation for the root cause formulated by the AI.
    Must be validated or refuted by concrete evidence.
    """
    __tablename__ = "hypotheses"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("investigation_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.5) # 0.0 to 1.0
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="PROPOSED") # PROPOSED, VALIDATED, REFUTED
    reasoning: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    # Relationships
    run: Mapped["InvestigationRun"] = relationship("InvestigationRun", back_populates="hypotheses")
    evidence_items: Mapped[List["EvidenceItem"]] = relationship("EvidenceItem", back_populates="hypothesis", cascade="all, delete-orphan")


class EvidenceItem(Base):
    """
    A concrete fact gathered by diagnostic tools or runbook retrieval
    that either supports or refutes a hypothesis.
    """
    __tablename__ = "evidence_items"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    hypothesis_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hypotheses.id", ondelete="CASCADE"), nullable=False, index=True)
    evidence_type: Mapped[str] = mapped_column(String(30), nullable=False) # LOG, METRIC, RUNBOOK, DEPLOYMENT
    content: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_payload: Mapped[dict] = mapped_column(JSONType, nullable=True, default=dict)
    supports_hypothesis: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    # Relationships
    hypothesis: Mapped["Hypothesis"] = relationship("Hypothesis", back_populates="evidence_items")


class ToolExecution(Base):
    """
    Audit log of every diagnostic tool invoked during an investigation run.
    Guarantees observability and transparency of AI agent actions.
    """
    __tablename__ = "tool_executions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("investigation_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    tool_name: Mapped[str] = mapped_column(String(100), nullable=False)
    input_arguments: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)
    output_result: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="SUCCESS") # SUCCESS, ERROR

    executed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    # Relationships
    run: Mapped["InvestigationRun"] = relationship("InvestigationRun", back_populates="tool_executions")
