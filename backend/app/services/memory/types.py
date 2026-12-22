from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional


class MemoryType(str, Enum):
    EPISODIC = "episodic"
    SEMANTIC = "semantic"


class MemoryStatus(str, Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    EXPIRED = "expired"
    DELETED = "deleted"


@dataclass
class MemoryCreate:
    customer_id: str
    memory_type: MemoryType | str
    memory_key: str
    content: str
    status: MemoryStatus | str = MemoryStatus.ACTIVE
    confidence: Optional[float] = None
    importance: Optional[int] = None
    source_type: Optional[str] = None
    source_id: Optional[str] = None
    source_ref_json: Optional[str] = None
    conversation_id: Optional[str] = None
    ticket_id: Optional[str] = None
    escalation_id: Optional[str] = None
    tool_execution_id: Optional[str] = None
    actor_type: Optional[str] = None
    expires_at: Optional[datetime] = None
    metadata_json: Optional[str] = None


@dataclass
class MemoryQuery:
    customer_id: str
    memory_type: Optional[MemoryType | str] = None
    status: Optional[MemoryStatus | str] = None
    statuses: list[str] = field(default_factory=list)
    memory_key: Optional[str] = None
    include_deleted: bool = False
    include_expired: bool = True
    limit: int = 50
    offset: int = 0
    now: Optional[datetime] = None


# --- M5-A2 Working memory assembly types (deterministic, request-time) ---


@dataclass
class WorkingMemoryBudget:
    max_messages: int = 20
    max_tool_results: int = 5
    max_chars_total: int = 8000
    max_chars_per_message: int = 1200
    max_chars_per_tool_result: int = 800
    tool_result_stale_seconds: int = 3600


@dataclass
class NormalizedMessage:
    id: Optional[str]
    source_role: str
    context_role: str
    content: str
    created_at: Optional[str]
    citations_present: bool
    metadata_summary: dict[str, Any]
    truncated: bool
    trusted_instruction: bool = False
    is_current: bool = False


@dataclass
class NormalizedToolResult:
    tool_name: str
    status: str
    created_at: Optional[str]
    refs: dict[str, Any]
    summary: str
    error: Optional[str]
    stale: bool
    excluded_fields: bool
    source: str  # persisted_tool_execution | trusted_server_current


@dataclass
class WorkingMemoryBundle:
    conversation_state: dict[str, Any]
    messages: list[NormalizedMessage]
    tool_results: list[NormalizedToolResult]
    references: dict[str, Any]
    memory_placeholders: dict[str, Any]
    truncation: dict[str, Any]
    prompt_blocks: str
    final_char_count: int
