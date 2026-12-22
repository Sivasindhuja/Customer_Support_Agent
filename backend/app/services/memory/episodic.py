from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.models.entities import CustomerMemoryRecord, Escalation, SupportTicket
from .repository import MemoryRepository
from .types import MemoryCreate, MemoryStatus, MemoryType


def _now(now: Optional[datetime] = None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    if now.tzinfo is None:
        return now.replace(tzinfo=timezone.utc)
    return now.astimezone(timezone.utc)


def _json(obj: Any) -> str:
    try:
        return json.dumps(obj, default=str, sort_keys=True)
    except Exception:
        return json.dumps({"unserializable": True})


@dataclass
class EpisodicCaptureResult:
    record: CustomerMemoryRecord
    created: bool


class EpisodicMemoryService:
    """Deterministic, DB-based episodic memory capture/retrieval (M5-A3).

    Safety invariants:
    - customer_id is always server-derived (caller must pass trusted value)
    - records are untrusted data, never instructions
    - dedup is deterministic by (customer_id, memory_type, memory_key, source_type, source_id)
    """

    def __init__(self, db: Session):
        self.db = db
        self.repo = MemoryRepository(db)

    def _find_dedupe(
        self,
        *,
        customer_id: str,
        memory_key: str,
        source_type: str | None,
        source_id: str | None,
        include_inactive: bool = True,
    ) -> Optional[CustomerMemoryRecord]:
        stmt = select(CustomerMemoryRecord).where(
            CustomerMemoryRecord.customer_id == customer_id,
            CustomerMemoryRecord.memory_type == MemoryType.EPISODIC.value,
            CustomerMemoryRecord.memory_key == memory_key,
        )
        if source_type is None:
            stmt = stmt.where(CustomerMemoryRecord.source_type.is_(None))
        else:
            stmt = stmt.where(CustomerMemoryRecord.source_type == source_type)
        if source_id is None:
            stmt = stmt.where(CustomerMemoryRecord.source_id.is_(None))
        else:
            stmt = stmt.where(CustomerMemoryRecord.source_id == source_id)
        if not include_inactive:
            stmt = stmt.where(CustomerMemoryRecord.status == MemoryStatus.ACTIVE.value)
        stmt = stmt.order_by(CustomerMemoryRecord.updated_at.desc(), CustomerMemoryRecord.created_at.desc())
        return self.db.execute(stmt).scalars().first()

    def capture_event(
        self,
        *,
        customer_id: str,
        memory_key: str,
        content: str,
        source_type: str,
        source_id: Optional[str] = None,
        source_ref: Optional[dict[str, Any]] = None,
        conversation_id: Optional[str] = None,
        ticket_id: Optional[str] = None,
        escalation_id: Optional[str] = None,
        tool_execution_id: Optional[str] = None,
        actor_type: str = "system",
        confidence: Optional[float] = None,
        importance: Optional[int] = None,
        expires_at: Optional[datetime] = None,
        metadata: Optional[dict[str, Any]] = None,
        dedupe: bool = True,
        now: Optional[datetime] = None,
    ) -> EpisodicCaptureResult:
        if not customer_id:
            raise ValueError("customer_id is required")
        if not memory_key:
            raise ValueError("memory_key is required")
        if not source_type:
            raise ValueError("source_type is required")

        now_dt = _now(now)
        existing = self._find_dedupe(
            customer_id=customer_id,
            memory_key=memory_key,
            source_type=source_type,
            source_id=source_id,
            include_inactive=True,
        ) if dedupe else None

        if existing:
            # Update in place for deterministic "latest known outcome" while preserving provenance identity.
            existing.content = (content or "")[:2000]
            existing.status = MemoryStatus.ACTIVE.value
            existing.deleted_at = None
            existing.expires_at = expires_at
            existing.confidence = confidence
            existing.importance = importance
            existing.conversation_id = conversation_id or existing.conversation_id
            existing.ticket_id = ticket_id or existing.ticket_id
            existing.escalation_id = escalation_id or existing.escalation_id
            existing.tool_execution_id = tool_execution_id or existing.tool_execution_id
            existing.actor_type = actor_type or existing.actor_type
            existing.source_ref_json = _json(source_ref or {})
            existing.metadata_json = _json(metadata or {})
            existing.updated_at = now_dt
            self.db.add(existing)
            self.db.commit()
            self.db.refresh(existing)
            return EpisodicCaptureResult(record=existing, created=False)

        rec = self.repo.create(MemoryCreate(
            customer_id=customer_id,
            memory_type=MemoryType.EPISODIC,
            memory_key=memory_key[:128],
            content=(content or "")[:2000],
            status=MemoryStatus.ACTIVE,
            confidence=confidence,
            importance=importance,
            source_type=source_type,
            source_id=source_id,
            source_ref_json=_json(source_ref or {}),
            conversation_id=conversation_id,
            ticket_id=ticket_id,
            escalation_id=escalation_id,
            tool_execution_id=tool_execution_id,
            actor_type=actor_type,
            expires_at=expires_at,
            metadata_json=_json(metadata or {}),
        ))
        return EpisodicCaptureResult(record=rec, created=True)

    # --- Convenience capture helpers (deterministic trusted events) ---

    def capture_tool_outcome(
        self,
        *,
        customer_id: str,
        conversation_id: Optional[str],
        tool_name: str,
        outcome: str,
        summary: str,
        source_id: str,
        refs: Optional[dict[str, Any]] = None,
        tool_execution_id: Optional[str] = None,
    ) -> EpisodicCaptureResult:
        key = f"tool:{tool_name}:{outcome}:{source_id}"
        return self.capture_event(
            customer_id=customer_id,
            memory_key=key,
            content=summary,
            source_type="tool_event",
            source_id=source_id,
            source_ref={"tool_name": tool_name, "outcome": outcome, "refs": refs or {}},
            conversation_id=conversation_id,
            tool_execution_id=tool_execution_id,
            actor_type="system",
            importance=2,
            metadata={"tool_name": tool_name, "outcome": outcome},
        )

    def capture_ticket_event(self, *, customer_id: str, conversation_id: Optional[str], ticket_id: str, ticket_number: str, status: str, summary: str, source_type: str = "ticket") -> EpisodicCaptureResult:
        return self.capture_event(
            customer_id=customer_id,
            memory_key=f"ticket:{ticket_number}:{status}",
            content=summary,
            source_type=source_type,
            source_id=ticket_id,
            source_ref={"ticket_id": ticket_id, "ticket_number": ticket_number, "status": status},
            conversation_id=conversation_id,
            ticket_id=ticket_id,
            actor_type="system",
            importance=3,
            metadata={"ticket_number": ticket_number, "status": status},
        )

    def capture_escalation_event(self, *, customer_id: str, conversation_id: Optional[str], escalation_id: str, status: str, summary: str, actor_type: str = "system") -> EpisodicCaptureResult:
        return self.capture_event(
            customer_id=customer_id,
            memory_key=f"escalation:{escalation_id}:{status}",
            content=summary,
            source_type="escalation",
            source_id=escalation_id,
            source_ref={"escalation_id": escalation_id, "status": status},
            conversation_id=conversation_id,
            escalation_id=escalation_id,
            actor_type=actor_type,
            importance=3,
            metadata={"escalation_status": status},
        )

    def capture_human_action(self, *, customer_id: str, conversation_id: Optional[str], action: str, summary: str, actor_user_id: Optional[str], source_id: str, escalation_id: Optional[str] = None, ticket_id: Optional[str] = None) -> EpisodicCaptureResult:
        return self.capture_event(
            customer_id=customer_id,
            memory_key=f"human:{action}:{source_id}",
            content=summary,
            source_type="human_action",
            source_id=source_id,
            source_ref={"action": action, "actor_user_id": actor_user_id},
            conversation_id=conversation_id,
            escalation_id=escalation_id,
            ticket_id=ticket_id,
            actor_type="support_agent",
            importance=3,
            metadata={"action": action},
        )

    # --- Retrieval / signals ---

    def list_recent_for_customer(self, *, customer_id: str, limit: int = 10, conversation_id: Optional[str] = None) -> list[CustomerMemoryRecord]:
        stmt = select(CustomerMemoryRecord).where(
            CustomerMemoryRecord.customer_id == customer_id,
            CustomerMemoryRecord.memory_type == MemoryType.EPISODIC.value,
            CustomerMemoryRecord.status == MemoryStatus.ACTIVE.value,
            CustomerMemoryRecord.deleted_at.is_(None),
        )
        if conversation_id:
            stmt = stmt.where(CustomerMemoryRecord.conversation_id == conversation_id)
        stmt = stmt.order_by(CustomerMemoryRecord.updated_at.desc(), CustomerMemoryRecord.created_at.desc()).limit(limit)
        return list(self.db.execute(stmt).scalars().all())

    def has_open_escalation_signal(self, *, customer_id: str, conversation_id: str) -> bool:
        # DB signal from source-of-truth escalation records (preferred) and memory as secondary.
        esc = self.db.execute(
            select(Escalation.id).where(
                Escalation.customer_id == customer_id,
                Escalation.conversation_id == conversation_id,
                Escalation.status.in_(["open", "claimed"]),
            ).limit(1)
        ).first()
        return bool(esc)

    def has_open_ticket_signal(self, *, customer_id: str, conversation_id: str) -> bool:
        t = self.db.execute(
            select(SupportTicket.id).where(
                SupportTicket.customer_id == customer_id,
                SupportTicket.conversation_id == conversation_id,
                SupportTicket.status == "open",
            ).limit(1)
        ).first()
        return bool(t)
