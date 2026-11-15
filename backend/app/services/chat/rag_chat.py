from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.entities import Conversation, Message, User
from app.schemas.chat import Citation
from app.services.chat import conversation_service
from app.services.knowledge.retrieval import RetrievalService
from app.services.llm.base import LLMMessage
from app.services.llm.factory import LLMService

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You are a helpful e-commerce customer support assistant. "
    "Answer the customer's question using ONLY the provided knowledge base context. "
    "If the context does not contain enough information to answer, clearly say so and ask a brief clarifying question or suggest what information/support is needed. "
    "Do not invent policies, order details, refunds, or actions. "
    "Be concise, factual, and polite. When you use information from the context, refer to the relevant sources (by title) in your answer when helpful."
)


class RAGChatService:
    def __init__(self, retrieval_service: Optional[RetrievalService] = None, llm_service: Optional[LLMService] = None):
        self.settings = get_settings()
        self.retrieval = retrieval_service or RetrievalService()
        self.llm = llm_service or LLMService()

    def _format_context(self, results) -> Tuple[str, List[Citation]]:
        citations: List[Citation] = []
        parts = []
        for i, r in enumerate(results, start=1):
            title = r.title or "Untitled"
            parts.append(
                f"[Source {i}] title={title} document_id={r.document_id} chunk_id={r.chunk_id}\n{r.text}"
            )
            citations.append(Citation(
                document_id=r.document_id,
                title=r.title,
                chunk_id=r.chunk_id,
                chunk_index=r.chunk_index,
                source_type=r.source_type,
                score=float(r.score) if r.score is not None else None,
            ))
        return "\n\n".join(parts), citations

    def _build_messages(self, history: List[Message], user_text: str, context_text: str) -> List[LLMMessage]:
        msgs: List[LLMMessage] = [LLMMessage(role="system", content=SYSTEM_PROMPT)]
        if context_text:
            msgs.append(LLMMessage(role="system", content=f"Knowledge base context:\n{context_text}"))
        else:
            msgs.append(LLMMessage(role="system", content="Knowledge base context: (no relevant approved documents found)"))

        # include recent history (excluding the just-added user message if passed separately)
        for m in history[-self.settings.chat_history_max_messages:]:
            if m.role == "customer":
                msgs.append(LLMMessage(role="user", content=m.content))
            elif m.role == "assistant":
                msgs.append(LLMMessage(role="assistant", content=m.content))
            elif m.role == "system":
                msgs.append(LLMMessage(role="system", content=m.content))
        # ensure current user message included
        if not history or history[-1].content != user_text or history[-1].role != "customer":
            msgs.append(LLMMessage(role="user", content=user_text))
        return msgs

    def answer(self, db: Session, user: User, message_text: str, conversation_id: Optional[str] = None) -> Dict[str, Any]:
        customer = conversation_service.get_customer_for_user(db, user)
        if not customer:
            raise PermissionError("Authenticated user is not linked to a customer account")

        # resolve/create conversation (customer-scoped)
        conv: Optional[Conversation] = None
        if conversation_id:
            conv = conversation_service.get_conversation_for_customer(db, conversation_id, customer.id)
            if not conv:
                raise LookupError("Conversation not found")
        if conv is None:
            conv = conversation_service.create_conversation(db, customer.id)

        # persist user message
        user_msg = conversation_service.add_message(db, conv.id, "customer", message_text)

        # retrieve approved-only evidence
        try:
            results = self.retrieval.search(db, message_text, top_k=self.settings.retrieval_top_k, approved_only=True)
        except Exception:
            logger.exception("retrieval_failed")
            results = []

        context_text, citations = self._format_context(results)
        insufficient = len(results) == 0

        # build history (include persisted user msg; _build_messages will avoid duplicating)
        history = conversation_service.list_messages(db, conv.id)
        llm_messages = self._build_messages(history, message_text, context_text)

        llm_resp = self.llm.generate(llm_messages)
        answer_text = (llm_resp.content or "").strip()

        # enforce insufficient-evidence behavior if retrieval empty and model didn't clearly hedge
        if insufficient:
            lower = answer_text.lower()
            hedge_markers = ["don't have", "do not have", "not enough information", "cannot find", "couldn't find", "can't find", "no relevant", "insufficient", "clarify", "could you", "can you provide"]
            if not any(h in lower for h in hedge_markers):
                answer_text = (
                    "I couldn't find relevant information in the approved support knowledge base to answer that confidently. "
                    "Could you share a bit more detail (for example, the product, order context, or specific policy you're asking about)?"
                )
            citations = []  # no evidence sources

        # append source note for grounded answers
        meta = {
            "provider": llm_resp.provider,
            "model": llm_resp.model,
            "fallback_used": bool(llm_resp.fallback_used),
            "insufficient_evidence": insufficient,
            "retrieved_count": len(results),
        }

        asst_msg = conversation_service.add_message(
            db,
            conv.id,
            "assistant",
            answer_text,
            citations=[c.model_dump() for c in citations],
            metadata=meta,
        )
        # refresh conversation
        db.refresh(conv)

        return {
            "conversation": conv,
            "user_message": user_msg,
            "assistant_message": asst_msg,
            "citations": citations,
            "insufficient_evidence": insufficient,
            "provider": llm_resp.provider,
            "model": llm_resp.model,
            "fallback_used": bool(llm_resp.fallback_used),
        }