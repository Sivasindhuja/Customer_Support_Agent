from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.entities import User
from app.schemas.chat import ConversationOut, MessageOut
from app.schemas.support import (
    SupportConversationDetail, SupportConversationSummary, SupportMessageOut, SupportQueueResponse, SupportReplyRequest, SupportResolveRequest,
    SupportTicketOut, SupportTicketListResponse, TicketResolveRequest, TicketReopenRequest,
    SupportEscalationOut, SupportEscalationListResponse,
)
from app.services.chat import conversation_service
from app.services import support_service

router = APIRouter(prefix="/support", tags=["support"])


def _msg_out(msg) -> SupportMessageOut:
    meta = conversation_service.parse_json_field(msg.metadata_json, {})
    return SupportMessageOut(id=msg.id, role=msg.role, content=msg.content, metadata=meta, created_at=msg.created_at)


def _conv_summary(conv) -> SupportConversationSummary:
    return SupportConversationSummary.model_validate(conv)


@router.get("/queue", response_model=SupportQueueResponse, dependencies=[Depends(require_roles("support_agent", "admin"))])
def get_queue(status: str | None = Query(default=None), db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    items = support_service.list_support_queue(db, status=status)
    return SupportQueueResponse(items=[_conv_summary(c) for c in items])


@router.get("/conversations/{conversation_id}", response_model=SupportConversationDetail, dependencies=[Depends(require_roles("support_agent", "admin"))])
def get_conversation_detail(conversation_id: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    conv = support_service.get_conversation(db, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    msgs = conversation_service.list_messages(db, conv.id)
    return SupportConversationDetail(**_conv_summary(conv).model_dump(), messages=[_msg_out(m) for m in msgs])


@router.post("/conversations/{conversation_id}/claim", response_model=SupportConversationSummary, dependencies=[Depends(require_roles("support_agent", "admin"))])
def claim_conversation(conversation_id: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    conv = support_service.get_conversation(db, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    try:
        conv = support_service.claim_conversation(db, conv=conv, agent=current_user)
    except PermissionError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        if str(e) == "stale_update":
            raise HTTPException(status_code=409, detail="Stale update: conversation was modified")
        raise
    return _conv_summary(conv)


@router.post("/conversations/{conversation_id}/reply", response_model=SupportMessageOut, dependencies=[Depends(require_roles("support_agent", "admin"))])
def reply(conversation_id: str, body: SupportReplyRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    conv = support_service.get_conversation(db, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    try:
        msg = support_service.reply_as_human(db, conv=conv, agent=current_user, message=body.message)
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    return _msg_out(msg)


@router.post("/conversations/{conversation_id}/resolve", response_model=SupportConversationSummary, dependencies=[Depends(require_roles("support_agent", "admin"))])
def resolve(conversation_id: str, body: SupportResolveRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    conv = support_service.get_conversation(db, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    try:
        conv = support_service.resolve_conversation(db, conv=conv, agent=current_user, resolution_note=body.resolution_note, return_to_ai=body.return_to_ai, expected_updated_at=body.expected_updated_at)
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        if str(e) == "stale_update":
            raise HTTPException(status_code=409, detail="Stale update: conversation was modified")
        raise
    return _conv_summary(conv)


@router.get("/tickets", response_model=SupportTicketListResponse, dependencies=[Depends(require_roles("support_agent", "admin"))])
def list_tickets(status: str | None = Query(default=None), db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    items = support_service.list_tickets(db, status=status)
    return SupportTicketListResponse(items=[SupportTicketOut.model_validate(t) for t in items])


@router.post("/tickets/{ticket_id}/resolve", response_model=SupportTicketOut, dependencies=[Depends(require_roles("support_agent", "admin"))])
def resolve_ticket(ticket_id: str, body: TicketResolveRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    ticket = support_service.get_ticket(db, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")
    ticket = support_service.resolve_ticket(db, ticket=ticket, agent=current_user, resolution_note=body.resolution_note)
    return SupportTicketOut.model_validate(ticket)


@router.post("/tickets/{ticket_id}/reopen", response_model=SupportTicketOut, dependencies=[Depends(require_roles("support_agent", "admin"))])
def reopen_ticket(ticket_id: str, body: TicketReopenRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    ticket = support_service.get_ticket(db, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")
    ticket = support_service.reopen_ticket(db, ticket=ticket, agent=current_user, reason=body.reason)
    return SupportTicketOut.model_validate(ticket)


@router.get("/escalations", response_model=SupportEscalationListResponse, dependencies=[Depends(require_roles("support_agent", "admin"))])
def list_escalations(status: str | None = Query(default=None), db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    items = support_service.list_escalations(db, status=status)
    return SupportEscalationListResponse(items=[SupportEscalationOut.model_validate(e) for e in items])
