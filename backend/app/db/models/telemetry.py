import uuid
from datetime import datetime
from sqlalchemy import String, Text, DateTime, Float, func, Index, JSON
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.dialects.postgresql import JSONB

from app.core.database import Base

JSONType = JSON().with_variant(JSONB(), "postgresql")

class ServiceLog(Base):
    """
    Simulated application log records stored for diagnostic analysis.
    The read-only log tool queries this table.
    """
    __tablename__ = "service_logs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    service_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    level: Mapped[str] = mapped_column(String(20), nullable=False, index=True) # INFO, WARN, ERROR, FATAL
    message: Mapped[str] = mapped_column(Text, nullable=False)
    log_metadata: Mapped[dict] = mapped_column(JSONType, nullable=True, default=dict)

    __table_args__ = (
        Index("idx_service_logs_service_time", "service_name", "timestamp"),
    )


class ServiceMetric(Base):
    """
    Time-series metric data points (CPU, memory, active connections, error rates).
    The read-only metric tool queries this table.
    """
    __tablename__ = "service_metrics"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    service_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    metric_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    labels: Mapped[dict] = mapped_column(JSONType, nullable=True, default=dict)

    __table_args__ = (
        Index("idx_service_metrics_lookup", "service_name", "metric_name", "timestamp"),
    )


class DeploymentHistory(Base):
    """
    Audit record of software deployments and configuration changes.
    The read-only deployment diff tool queries this table.
    """
    __tablename__ = "deployment_history"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    service_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    deployed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(50), nullable=False)
    commit_sha: Mapped[str] = mapped_column(String(40), nullable=False)
    author: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    diff_summary: Mapped[str] = mapped_column(Text, nullable=False)
