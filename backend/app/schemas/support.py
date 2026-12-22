from __future__ import annotations

from datetime import datetime
from typing import Any, List, Optional

from pydantic import BaseModel, Field


class SupportConversationSummary(BaseModel):
    id: str
    customer_id: str
    status: str
    control_mode: str
    assigned_agent_id: Optional[str] = None
    title: Optional[str] = None
    last_message_at: Optional[datetime] = None
    escalated_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class SupportMessageOut(BaseModel):
    id: str
    role: str
    content: str
    metadata: dict = Field(default_factory=dict)
    created_at: datetime


class SupportConversationDetail(SupportConversationSummary):
    messages: List[SupportMessageOut] = Field(default_factory=list)


class SupportReplyRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


class SupportResolveRequest(BaseModel):
    resolution_note: Optional[str] = Field(default=None, max_length=2000)
    return_to_ai: bool = False
    expected_updated_at: Optional[datetime] = None


class SupportQueueResponse(BaseModel):
    items: List[SupportConversationSummary]


class SupportTicketOut(BaseModel):
    id: str
    ticket_number: str
    conversation_id: Optional[str] = None
    customer_id: str
    order_id: Optional[str] = None
    category: str
    description: str
    status: str
    priority: str
    resolution_note: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class SupportTicketListResponse(BaseModel):
    items: List[SupportTicketOut]


class TicketResolveRequest(BaseModel):
    resolution_note: Optional[str] = Field(default=None, max_length=2000)


class TicketReopenRequest(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=2000)


class SupportEscalationOut(BaseModel):
    id: str
    conversation_id: str
    ticket_id: Optional[str] = None
    customer_id: str
    reason: str
    summary: str
    queue: str
    status: str
    owner_agent_id: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    resolved_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class SupportEscalationListResponse(BaseModel):
    items: List[SupportEscalationOut]
