from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import Conversation, Customer, Message, User


def _utcnow():
    return datetime.now(timezone.utc)


def get_customer_for_user(db: Session, user: User) -> Optional[Customer]:
    # server-side identity resolution only
    if getattr(user, "customer", None):
        return user.customer
    if getattr(user, "customer_id", None):
        return db.get(Customer, user.customer_id)
    # fallback lookup
    stmt = select(Customer).where(Customer.user_id == user.id)
    return db.execute(stmt).scalar_one_or_none()


def create_conversation(db: Session, customer_id: str, title: Optional[str] = None) -> Conversation:
    conv = Conversation(customer_id=customer_id, status="open", title=title)
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return conv


def list_conversations(db: Session, customer_id: str) -> List[Conversation]:
    stmt = select(Conversation).where(Conversation.customer_id == customer_id).order_by(Conversation.updated_at.desc(), Conversation.created_at.desc())
    return list(db.execute(stmt).scalars().all())


def get_conversation_for_customer(db: Session, conversation_id: str, customer_id: str) -> Optional[Conversation]:
    stmt = select(Conversation).where(Conversation.id == conversation_id, Conversation.customer_id == customer_id)
    return db.execute(stmt).scalar_one_or_none()


def list_messages(db: Session, conversation_id: str) -> List[Message]:
    stmt = select(Message).where(Message.conversation_id == conversation_id).order_by(Message.created_at.asc(), Message.id.asc())
    msgs = list(db.execute(stmt).scalars().all())
    # Ensure stable chronological order even if timestamps collide
    msgs.sort(key=lambda m: (m.created_at or datetime.min.replace(tzinfo=timezone.utc), m.id or ""))
    return msgs


def _aware_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def add_message(db: Session, conversation_id: str, role: str, content: str, citations: Optional[list] = None, metadata: Optional[dict] = None) -> Message:
    now = _utcnow()
    # Ensure monotonic ordering within a conversation
    last = db.execute(
        select(Message).where(Message.conversation_id == conversation_id).order_by(Message.created_at.desc(), Message.id.desc())
    ).scalars().first()
    if last and last.created_at:
        try:
            last_dt = _aware_utc(last.created_at)
            if last_dt >= now:
                from datetime import timedelta
                now = last_dt + timedelta(microseconds=1)
        except Exception:
            pass
    msg = Message(
        conversation_id=conversation_id,
        role=role,
        content=content,
        citations_json=json.dumps(citations) if citations else None,
        metadata_json=json.dumps(metadata) if metadata else None,
        created_at=now,
    )
    db.add(msg)
    conv = db.get(Conversation, conversation_id)
    if conv:
        conv.last_message_at = msg.created_at
        if not conv.title and role == "customer":
            conv.title = (content[:60] + ("…" if len(content) > 60 else "")).strip() or "Conversation"
        db.add(conv)
    db.commit()
    db.refresh(msg)
    return msg


def parse_json_field(value: Optional[str], default):
    if not value:
        return default
    try:
        return json.loads(value)
    except Exception:
        return default