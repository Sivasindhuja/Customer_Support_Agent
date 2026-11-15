from __future__ import annotations

from typing import Any, Dict, Optional
from pydantic import BaseModel, Field, field_validator


class LookupOrderArgs(BaseModel):
    order_number: str = Field(..., min_length=3, max_length=64)

    @field_validator("order_number")
    @classmethod
    def norm(cls, v: str) -> str:
        return v.strip().upper()


class CheckRefundEligibilityArgs(BaseModel):
    order_number: str = Field(..., min_length=3, max_length=64)
    reason: Optional[str] = Field(default=None, max_length=500)

    @field_validator("order_number")
    @classmethod
    def norm(cls, v: str) -> str:
        return v.strip().upper()


class CreateSupportTicketArgs(BaseModel):
    category: str = Field(..., min_length=2, max_length=64)
    description: str = Field(..., min_length=5, max_length=2000)
    order_number: Optional[str] = Field(default=None, max_length=64)
    idempotency_key: Optional[str] = Field(default=None, max_length=128)

    @field_validator("order_number")
    @classmethod
    def norm_order(cls, v: Optional[str]) -> Optional[str]:
        return v.strip().upper() if v else v

    @field_validator("category")
    @classmethod
    def norm_cat(cls, v: str) -> str:
        return v.strip().lower().replace(" ", "_")


class EscalateToHumanArgs(BaseModel):
    reason: str = Field(..., min_length=3, max_length=255)
    summary: str = Field(..., min_length=5, max_length=2000)
    queue: str = Field(default="general", max_length=64)
    ticket_id: Optional[str] = Field(default=None, max_length=32)
    idempotency_key: Optional[str] = Field(default=None, max_length=128)

    @field_validator("queue")
    @classmethod
    def norm_queue(cls, v: str) -> str:
        return v.strip().lower().replace(" ", "_") or "general"


class ToolResult(BaseModel):
    ok: bool
    tool: str
    data: Dict[str, Any] = Field(default_factory=dict)
    error: Optional[str] = None
    error_code: Optional[str] = None
    retryable: bool = False
    user_message: Optional[str] = None
    state: Optional[str] = None  # e.g. ticket_created, escalated, eligibility_checked
    refs: Dict[str, Any] = Field(default_factory=dict)