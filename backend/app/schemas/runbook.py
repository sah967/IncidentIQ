import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field


class RunbookCreate(BaseModel):
    title: str = Field(..., min_length=3, max_length=255)
    category: str = Field(default="RUNBOOK", pattern="^(RUNBOOK|ARCHITECTURE|POSTMORTEM)$")
    service_name: Optional[str] = Field(default=None, max_length=100)
    content: str = Field(..., min_length=10)
    tags: List[str] = Field(default_factory=list)
    author: str = Field(default="SRE Team", max_length=100)


class RunbookResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    category: str
    service_name: Optional[str] = None
    content: str
    doc_metadata: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime
