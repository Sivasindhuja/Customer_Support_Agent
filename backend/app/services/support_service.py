from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import AuditEvent, Conversation, Escalation, Message, SupportTicket, User
from app.services.chat import conversation_service
from app.services.memory.episodic import EpisodicMemoryService


def _now():
    return datetime.now(timezone.utc)


def _audit(db: Session, *, actor: User, action: str, resource_type: str, resource_id: Optional[str], outcome: str, details: Optional[dict] = None, conversation_id: Optional[str] = None):
    db.add(AuditEvent(
        actor_user_id=actor.id,
        actor_role=actor.role,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        outcome=outcome,
        conversation_id=conversation_id,
        details_json=json.dumps(details or {}, default=str),
    ))


def list_support_queue(db: Session, *, status: Optional[str] = None) -> List[Conversation]:
    stmt = select(Conversation)
    if status:
        stmt = stmt.where(Conversation.status == status)
    else:
        stmt = stmt.where(Conversation.control_mode.in_(["human_pending", "human_active", "escalated"]))
    stmt = stmt.order_by(Conversation.updated_at.desc())
    return list(db.execute(stmt).scalars().all())


def get_conversation(db: Session, conversation_id: str) -> Optional[Conversation]:
    return db.get(Conversation, conversation_id)


def _check_version(conv: Conversation, expected_updated_at):
    if expected_updated_at is None:
        return
    cur = conv.updated_at
    exp = expected_updated_at
    if cur is None:
        return
    if cur.tzinfo is None:
        from datetime import timezone as _tz
        cur = cur.replace(tzinfo=_tz.utc)
    if exp.tzinfo is None:
        from datetime import timezone as _tz
        exp = exp.replace(tzinfo=_tz.utc)
    if cur != exp:
        raise ValueError("stale_update")


def claim_conversation(db: Session, *, conv: Conversation, agent: User, expected_updated_at=None) -> Conversation:
    _check_version(conv, expected_updated_at)
    if getattr(conv, "control_mode", "ai") == "human_active" and conv.assigned_agent_id and conv.assigned_agent_id != agent.id:
        raise PermissionError("Conversation already claimed by another agent")
    conv.control_mode = "human_active"
    conv.assigned_agent_id = agent.id
    conv.status = "escalated"
    conv.human_control_updated_at = _now()
    # mark escalation claimed if exists
    esc = db.execute(select(Escalation).where(Escalation.conversation_id == conv.id, Escalation.status == "open").order_by(Escalation.created_at.desc())).scalars().first()
    if esc:
        esc.status = "claimed"
        esc.owner_agent_id = agent.id
        db.add(esc)
    _audit(db, actor=agent, action="support.claim_conversation", resource_type="conversation", resource_id=conv.id, outcome="success", conversation_id=conv.id)
    db.add(conv)
    db.commit()
    db.refresh(conv)
    try:
        EpisodicMemoryService(db).capture_human_action(
            customer_id=conv.customer_id, conversation_id=conv.id, action="claim", 
            summary=f"Support agent claimed conversation {conv.id}.", actor_user_id=agent.id, source_id=conv.id,
            escalation_id=esc.id if esc else None,
        )
    except Exception:
        pass
    return conv


def reply_as_human(db: Session, *, conv: Conversation, agent: User, message: str) -> Message:
    if getattr(conv, "control_mode", "ai") != "human_active" or conv.assigned_agent_id != agent.id:
        # allow admin override if claimed? keep simple
        if not (agent.role == "admin" and getattr(conv, "control_mode", "") in {"human_active", "human_pending"}):
            raise PermissionError("Conversation must be claimed by you before replying")
    msg = conversation_service.add_message(db, conv.id, "human_agent", message, metadata={"agent_user_id": agent.id, "agent_role": agent.role})
    conv.last_message_at = _now()
    conv.human_control_updated_at = _now()
    _audit(db, actor=agent, action="support.reply", resource_type="conversation", resource_id=conv.id, outcome="success", conversation_id=conv.id)
    db.add(conv)
    db.commit()
    db.refresh(msg)
    try:
        EpisodicMemoryService(db).capture_human_action(
            customer_id=conv.customer_id, conversation_id=conv.id, action="reply",
            summary=f"Human support replied in conversation {conv.id}.", actor_user_id=agent.id, source_id=msg.id,
        )
    except Exception:
        pass
    return msg


def resolve_conversation(db: Session, *, conv: Conversation, agent: User, resolution_note: Optional[str] = None, return_to_ai: bool = False, expected_updated_at=None) -> Conversation:
    _check_version(conv, expected_updated_at)
    if getattr(conv, "control_mode", "ai") not in {"human_active", "human_pending"} and agent.role != "admin":
        raise PermissionError("Conversation is not in human-control state")
    now = _now()
    conv.resolution_summary = resolution_note or conv.resolution_summary
    conv.human_control_updated_at = now
    if return_to_ai:
        conv.control_mode = "ai"
        conv.status = "open"
        conv.assigned_agent_id = None
    else:
        conv.control_mode = "resolved"
        conv.status = "resolved"
    # resolve escalations/tickets
    esc = db.execute(select(Escalation).where(Escalation.conversation_id == conv.id, Escalation.status.in_(["open", "claimed"])).order_by(Escalation.created_at.desc())).scalars().first()
    if esc:
        esc.status = "resolved"
        esc.resolved_at = now
        esc.owner_agent_id = esc.owner_agent_id or agent.id
        db.add(esc)
    if not return_to_ai:
        tickets = list(db.execute(select(SupportTicket).where(SupportTicket.conversation_id == conv.id, SupportTicket.status == "open")).scalars().all())
        for t in tickets:
            t.status = "resolved"
            t.resolution_note = resolution_note or t.resolution_note
            db.add(t)
    _audit(db, actor=agent, action="support.resolve_conversation", resource_type="conversation", resource_id=conv.id, outcome="success", details={"return_to_ai": return_to_ai}, conversation_id=conv.id)
    db.add(conv)
    db.commit()
    db.refresh(conv)
    try:
        EpisodicMemoryService(db).capture_human_action(
            customer_id=conv.customer_id, conversation_id=conv.id, action=("resolve_return_to_ai" if return_to_ai else "resolve"),
            summary=f"Conversation {conv.id} {'returned to AI' if return_to_ai else 'resolved'} by human support.", actor_user_id=agent.id, source_id=conv.id,
            escalation_id=esc.id if esc else None,
        )
    except Exception:
        pass
    return conv

def list_tickets(db: Session, *, status: Optional[str] = None) -> List[SupportTicket]:
    stmt = select(SupportTicket)
    if status:
        stmt = stmt.where(SupportTicket.status == status)
    stmt = stmt.order_by(SupportTicket.updated_at.desc())
    return list(db.execute(stmt).scalars().all())


def get_ticket(db: Session, ticket_id: str) -> Optional[SupportTicket]:
    return db.get(SupportTicket, ticket_id)


def resolve_ticket(db: Session, *, ticket: SupportTicket, agent: User, resolution_note: Optional[str] = None) -> SupportTicket:
    if ticket.status == "resolved":
        return ticket
    ticket.status = "resolved"
    ticket.resolution_note = resolution_note or ticket.resolution_note
    db.add(ticket)
    _audit(db, actor=agent, action="support.resolve_ticket", resource_type="support_ticket", resource_id=ticket.id, outcome="success", details={"resolution_note": resolution_note})
    db.commit()
    db.refresh(ticket)
    return ticket


def reopen_ticket(db: Session, *, ticket: SupportTicket, agent: User, reason: Optional[str] = None) -> SupportTicket:
    if ticket.status != "resolved":
        return ticket
    ticket.status = "open"
    ticket.resolution_note = reason or ticket.resolution_note
    db.add(ticket)
    _audit(db, actor=agent, action="support.reopen_ticket", resource_type="support_ticket", resource_id=ticket.id, outcome="success", details={"reason": reason})
    db.commit()
    db.refresh(ticket)
    return ticket


def list_escalations(db: Session, *, status: Optional[str] = None) -> List[Escalation]:
    stmt = select(Escalation)
    if status:
        stmt = stmt.where(Escalation.status == status)
    stmt = stmt.order_by(Escalation.created_at.desc())
    return list(db.execute(stmt).scalars().all())
