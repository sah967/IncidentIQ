import uuid
from datetime import datetime
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field, ConfigDict

# --- Request Schemas ---

class IncidentCreate(BaseModel):
    title: str = Field(..., min_length=5, max_length=255, description="Brief summary of the incident")
    service_name: str = Field(..., min_length=2, max_length=100, description="Affected service, e.g. payment-service")
    severity: str = Field(default="SEV2", pattern="^(SEV1|SEV2|SEV3)$", description="Severity: SEV1, SEV2, or SEV3")
    raw_alert_payload: str = Field(
        ...,
        min_length=10,
        max_length=8000,
        description="Raw alert text, error message, or JSON payload",
    )

# --- Response Sub-Entities ---

class EvidenceItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    hypothesis_id: uuid.UUID
    evidence_type: str # LOG, METRIC, RUNBOOK, DEPLOYMENT
    content: str
    metadata_payload: Dict[str, Any] = Field(default_factory=dict)
    supports_hypothesis: bool
    created_at: datetime

class HypothesisResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    statement: str
    confidence_score: float
    status: str # PROPOSED, VALIDATED, CONFIRMED, REFUTED, INCONCLUSIVE
    reasoning: Optional[str] = None
    created_at: datetime
    evidence_items: List[EvidenceItemResponse] = Field(default_factory=list)

class ToolExecutionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tool_name: str
    input_arguments: Dict[str, Any]
    output_result: Dict[str, Any]
    duration_ms: int
    status: str
    executed_at: datetime

class InvestigationRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    incident_id: uuid.UUID
    status: str # PENDING, RUNNING, COMPLETED, FAILED
    final_summary: Optional[str] = None
    root_cause_conclusion: Optional[str] = None
    started_at: datetime
    completed_at: Optional[datetime] = None
    hypotheses: List[HypothesisResponse] = Field(default_factory=list)
    tool_executions: List[ToolExecutionResponse] = Field(default_factory=list)

# --- Top-Level Responses ---

class IncidentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    service_name: str
    severity: str
    status: str
    raw_alert_payload: str
    created_at: datetime
    resolved_at: Optional[datetime] = None
    latest_run_id: Optional[uuid.UUID] = None
    latest_run_status: Optional[str] = None
    run_count: int = 0

class IncidentDetailResponse(IncidentResponse):
    """
    Detailed incident view containing all historical investigation runs,
    hypotheses, evidence items, and tool execution traces.
    """
    runs: List[InvestigationRunResponse] = Field(default_factory=list)
