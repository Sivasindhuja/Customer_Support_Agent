from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class Citation(BaseModel):
    document_id: Optional[str] = None
    title: Optional[str] = None
    chunk_id: Optional[str] = None
    chunk_index: Optional[int] = None
    source_type: Optional[str] = None
    score: Optional[float] = None


class MessageOut(BaseModel):
    id: str
    role: str
    content: str
    citations: List[Citation] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime

    model_config = {"from_attributes": True}


class ConversationOut(BaseModel):
    id: str
    customer_id: str
    status: str
    control_mode: Optional[str] = "ai"
    assigned_agent_id: Optional[str] = None
    title: Optional[str] = None
    last_message_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ConversationDetail(ConversationOut):
    messages: List[MessageOut] = Field(default_factory=list)


class ConversationList(BaseModel):
    items: List[ConversationOut]


class CreateConversationRequest(BaseModel):
    title: Optional[str] = None


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: Optional[str] = None


class ChatResponse(BaseModel):
    conversation: ConversationOut
    user_message: MessageOut
    assistant_message: MessageOut
    citations: List[Citation] = Field(default_factory=list)
    insufficient_evidence: bool = False
    provider: Optional[str] = None
    model: Optional[str] = None
    fallback_used: bool = False