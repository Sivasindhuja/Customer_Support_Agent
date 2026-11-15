from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.entities import User
from app.schemas.chat import (
    ChatRequest,
    ChatResponse,
    Citation,
    ConversationDetail,
    ConversationList,
    ConversationOut,
    CreateConversationRequest,
    MessageOut,
)
from app.services.chat import conversation_service
from app.services.agent.orchestrator import AgentOrchestrator

router = APIRouter(tags=["chat"])


def _msg_out(msg) -> MessageOut:
    citations = conversation_service.parse_json_field(msg.citations_json, [])
    metadata = conversation_service.parse_json_field(msg.metadata_json, {})
    return MessageOut(
        id=msg.id,
        role=msg.role,
        content=msg.content,
        citations=citations,
        metadata=metadata,
        created_at=msg.created_at,
    )


def _conv_out(conv) -> ConversationOut:
    return ConversationOut.model_validate(conv)


@router.post("/conversations", response_model=ConversationOut, dependencies=[Depends(require_roles("customer"))])
def create_conversation(body: CreateConversationRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    customer = conversation_service.get_customer_for_user(db, current_user)
    if not customer:
        raise HTTPException(status_code=403, detail="Customer account not found")
    conv = conversation_service.create_conversation(db, customer.id, title=body.title)
    return _conv_out(conv)


@router.get("/conversations", response_model=ConversationList, dependencies=[Depends(require_roles("customer"))])
def list_conversations(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    customer = conversation_service.get_customer_for_user(db, current_user)
    if not customer:
        raise HTTPException(status_code=403, detail="Customer account not found")
    items = conversation_service.list_conversations(db, customer.id)
    return ConversationList(items=[_conv_out(c) for c in items])


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail, dependencies=[Depends(require_roles("customer"))])
def get_conversation(conversation_id: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    customer = conversation_service.get_customer_for_user(db, current_user)
    if not customer:
        raise HTTPException(status_code=403, detail="Customer account not found")
    conv = conversation_service.get_conversation_for_customer(db, conversation_id, customer.id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    msgs = conversation_service.list_messages(db, conv.id)
    return ConversationDetail(**_conv_out(conv).model_dump(), messages=[_msg_out(m) for m in msgs])


@router.post("/chat", response_model=ChatResponse, dependencies=[Depends(require_roles("customer"))])
def chat(body: ChatRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    svc = AgentOrchestrator()
    try:
        result = svc.handle(db, current_user, body.message, conversation_id=body.conversation_id)
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Chat failed: {e}")

    return ChatResponse(
        conversation=_conv_out(result["conversation"]),
        user_message=_msg_out(result["user_message"]),
        assistant_message=_msg_out(result["assistant_message"]),
        citations=[c if isinstance(c, Citation) else Citation(**c) for c in result.get("citations", [])],
        insufficient_evidence=bool(result.get("insufficient_evidence")),
        provider=result.get("provider"),
        model=result.get("model"),
        fallback_used=bool(result.get("fallback_used")),
    )