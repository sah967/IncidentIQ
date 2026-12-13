import uuid
from typing import TypedDict, List, Dict, Any, Optional

class HypothesisState(TypedDict):
    id: str
    statement: str
    confidence_score: float
    status: str # "PROPOSED", "VALIDATED", "REFUTED"
    reasoning: str

class EvidenceState(TypedDict):
    id: str
    hypothesis_id: str
    evidence_type: str # "LOG", "METRIC", "RUNBOOK", "DEPLOYMENT"
    content: str
    supports_hypothesis: bool
    metadata: Dict[str, Any]

class IncidentState(TypedDict):
    """
    The complete state monad passed through the LangGraph state machine.
    Every node reads from and writes to this dictionary.
    """
    incident_id: str
    run_id: str
    service_name: str
    alert_title: str
    raw_alert_payload: str
    
    # Knowledge retrieved via Hybrid RAG
    relevant_runbooks: List[Dict[str, Any]]
    
    # Hypotheses formed and updated by the AI
    hypotheses: List[HypothesisState]
    
    # Concrete evidence collected by diagnostic tools
    evidence_items: List[EvidenceState]
    
    # Tool execution history (audit and context)
    tool_history: List[Dict[str, Any]]
    
    # Loop bounds (prevents infinite cycles)
    iteration_count: int
    max_iterations: int
    ready_to_conclude: bool
    
    # Final outputs
    investigation_status: str # "INVESTIGATING", "COMPLETED", "FAILED"
    root_cause_conclusion: Optional[str]
    final_postmortem: Optional[str]
