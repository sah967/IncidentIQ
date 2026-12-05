import uuid
from typing import List, Optional
from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    role: str = Field(..., pattern="^(user|assistant)$")
    content: str = Field(..., min_length=1, max_length=4000)


class AssistantAskRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=2000)
    incident_id: Optional[uuid.UUID] = None
    run_id: Optional[uuid.UUID] = None
    service_name: Optional[str] = None
    history: List[ChatMessage] = Field(default_factory=list)


class AssistantSource(BaseModel):
    title: str
    category: str
    service_name: Optional[str] = None
    score: float = 0.0


class AssistantAskResponse(BaseModel):
    answer: str
    provider: str
    model: str
    sources: List[AssistantSource] = Field(default_factory=list)
