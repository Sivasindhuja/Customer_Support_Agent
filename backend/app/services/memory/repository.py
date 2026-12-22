from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Iterable, Optional

from sqlalchemy import Select, and_, or_, select
from sqlalchemy.orm import Session

from app.models.entities import CustomerMemoryRecord
from .types import MemoryCreate, MemoryQuery, MemoryStatus, MemoryType


def _enum_value(v: Any) -> Any:
    return v.value if hasattr(v, "value") else v


def _now(now: Optional[datetime] = None) -> datetime:
    if now is not None:
        return now
    return datetime.now(timezone.utc)


class MemoryRepository:
    """DB-based, customer-scoped memory record repository (M5-A1 foundations)."""

    def __init__(self, db: Session):
        self.db = db

    def create(self, data: MemoryCreate) -> CustomerMemoryRecord:
        record = CustomerMemoryRecord(
            customer_id=data.customer_id,
            memory_type=_enum_value(data.memory_type),
            memory_key=data.memory_key,
            content=data.content,
            status=_enum_value(data.status),
            confidence=data.confidence,
            importance=data.importance,
            source_type=data.source_type,
            source_id=data.source_id,
            source_ref_json=data.source_ref_json,
            conversation_id=data.conversation_id,
            ticket_id=data.ticket_id,
            escalation_id=data.escalation_id,
            tool_execution_id=data.tool_execution_id,
            actor_type=data.actor_type,
            expires_at=data.expires_at,
            metadata_json=data.metadata_json,
        )
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)
        return record

    def get_by_id_for_customer(self, memory_id: str, customer_id: str, include_deleted: bool = False) -> Optional[CustomerMemoryRecord]:
        stmt = select(CustomerMemoryRecord).where(
            CustomerMemoryRecord.id == memory_id,
            CustomerMemoryRecord.customer_id == customer_id,
        )
        if not include_deleted:
            stmt = stmt.where(CustomerMemoryRecord.status != MemoryStatus.DELETED.value)
        return self.db.execute(stmt).scalar_one_or_none()

    def _apply_query_filters(self, stmt: Select, query: MemoryQuery) -> Select:
        conditions = [CustomerMemoryRecord.customer_id == query.customer_id]
        if query.memory_type:
            conditions.append(CustomerMemoryRecord.memory_type == _enum_value(query.memory_type))
        if query.status:
            conditions.append(CustomerMemoryRecord.status == _enum_value(query.status))
        if query.statuses:
            conditions.append(CustomerMemoryRecord.status.in_(list(query.statuses)))
        if query.memory_key:
            conditions.append(CustomerMemoryRecord.memory_key == query.memory_key)
        if not query.include_deleted and query.status != MemoryStatus.DELETED.value:
            conditions.append(CustomerMemoryRecord.status != MemoryStatus.DELETED.value)
        if not query.include_expired:
            now = _now(query.now)
            conditions.append(
                or_(
                    CustomerMemoryRecord.expires_at.is_(None),
                    CustomerMemoryRecord.expires_at > now,
                )
            )
            conditions.append(CustomerMemoryRecord.status != MemoryStatus.EXPIRED.value)
        stmt = stmt.where(and_(*conditions))
        return stmt

    def list(self, query: MemoryQuery) -> list[CustomerMemoryRecord]:
        stmt = select(CustomerMemoryRecord)
        stmt = self._apply_query_filters(stmt, query)
        stmt = stmt.order_by(CustomerMemoryRecord.updated_at.desc(), CustomerMemoryRecord.created_at.desc())
        if query.offset:
            stmt = stmt.offset(query.offset)
        if query.limit is not None:
            stmt = stmt.limit(query.limit)
        return list(self.db.execute(stmt).scalars().all())

    def list_active_for_retrieval(
        self,
        customer_id: str,
        memory_type: Optional[MemoryType | str] = None,
        limit: int = 10,
        now: Optional[datetime] = None,
    ) -> list[CustomerMemoryRecord]:
        """DB-based retrieval primitive (no vector search), customer-scoped, active/non-expired only."""
        q = MemoryQuery(
            customer_id=customer_id,
            memory_type=memory_type,
            status=MemoryStatus.ACTIVE,
            include_deleted=False,
            include_expired=False,
            limit=limit,
            now=_now(now),
        )
        return self.list(q)

    def update_fields(self, memory_id: str, customer_id: str, **fields: Any) -> Optional[CustomerMemoryRecord]:
        record = self.get_by_id_for_customer(memory_id, customer_id, include_deleted=True)
        if not record:
            return None
        # never allow moving record across customers
        fields.pop("customer_id", None)
        for k, v in fields.items():
            if hasattr(record, k):
                setattr(record, k, _enum_value(v))
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)
        return record

    def mark_deleted(self, memory_id: str, customer_id: str, now: Optional[datetime] = None) -> Optional[CustomerMemoryRecord]:
        ts = _now(now)
        return self.update_fields(
            memory_id,
            customer_id,
            status=MemoryStatus.DELETED.value,
            deleted_at=ts,
        )

    def hard_delete(self, memory_id: str, customer_id: str) -> bool:
        record = self.get_by_id_for_customer(memory_id, customer_id, include_deleted=True)
        if not record:
            return False
        self.db.delete(record)
        self.db.commit()
        return True
