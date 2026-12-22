from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import Conversation, Escalation, SupportTicket, User
from app.services.agent.executor import ToolExecutor
from app.services.agent.schemas import ToolResult
from app.services.agent.tools import ToolContext
from app.services.agent.prompt_injection import detect_prompt_injection, safe_injection_response
from app.services.chat import conversation_service
from app.services.chat.rag_chat import RAGChatService
from app.services.observability.metrics import metrics
from app.services.memory.repository import MemoryRepository
from app.services.memory.types import MemoryCreate
from app.core.request_context import get_request_id

logger = logging.getLogger(__name__)

ORDER_RE = re.compile(r"\bORD-\d{3,}\b", re.IGNORECASE)
TICKET_RE = re.compile(r"\bTKT-[A-Z0-9]{4,}\b", re.IGNORECASE)


@dataclass
class OrchestratorDecision:
    action: str  # rag|tool|escalate|respond
    tool_name: Optional[str] = None
    tool_args: Dict[str, Any] = field(default_factory=dict)
    reason: Optional[str] = None


class AgentOrchestrator:
    def __init__(self, rag_service: Optional[RAGChatService] = None, executor: Optional[ToolExecutor] = None):
        self.rag = rag_service or RAGChatService()
        self.executor = executor or ToolExecutor()

    def _extract_order_number(self, text: str) -> Optional[str]:
        m = ORDER_RE.search(text or "")
        return m.group(0).upper() if m else None

    def _detect_intent(self, text: str) -> OrchestratorDecision:
        t = (text or "").strip()
        tl = t.lower()
        order = self._extract_order_number(t)

        if any(k in tl for k in ["talk to a human", "human agent", "real person", "escalate", "speak to support agent", "contact support agent"]):
            return OrchestratorDecision(action="tool", tool_name="escalate_to_human", tool_args={
                "reason": "customer_requested_human",
                "summary": t[:500] or "Customer requested human assistance.",
                "queue": "general",
                "idempotency_key": None,
            }, reason="explicit_human_request")

        # Explicit ticket creation should take priority over generic order lookup.
        if any(k in tl for k in ["create a ticket", "create ticket", "open a ticket", "open ticket", "support ticket", "file a ticket"]):
            category = "general"
            if "refund" in tl: category = "refund"
            elif "delivery" in tl or "shipping" in tl: category = "shipping"
            elif "damaged" in tl or "broken" in tl: category = "damaged_item"
            return OrchestratorDecision(action="tool", tool_name="create_support_ticket", tool_args={
                "category": category,
                "description": t[:1000] or "Customer requested support ticket.",
                "order_number": order,
            }, reason="ticket_request")

        if "refund" in tl and any(k in tl for k in ["eligible", "eligibility", "can i get", "am i eligible", "qualify", "refund for"]):
            if order:
                return OrchestratorDecision(action="tool", tool_name="check_refund_eligibility", tool_args={"order_number": order, "reason": t[:300]}, reason="refund_eligibility_request")
            return OrchestratorDecision(action="respond", reason="refund_missing_order", tool_args={"clarify": "refund_order"})

        if order and any(k in tl for k in ["order", "where is", "status", "track", "tracking", "delivery", "shipped", "arrive", "lookup", "details"]):
            return OrchestratorDecision(action="tool", tool_name="lookup_order", tool_args={"order_number": order}, reason="order_lookup_request")
        if any(k in tl for k in ["lookup order", "check my order", "order status", "track my order", "where is my order"]):
            if order:
                return OrchestratorDecision(action="tool", tool_name="lookup_order", tool_args={"order_number": order}, reason="order_lookup_request")
            return OrchestratorDecision(action="respond", reason="order_missing_number", tool_args={"clarify": "order_number"})

        return OrchestratorDecision(action="rag", reason="default_rag")

    def _format_tool_response(self, decision: OrchestratorDecision, result: ToolResult, user_text: str) -> Tuple[str, Dict[str, Any]]:
        meta: Dict[str, Any] = {
            "orchestrator_action": decision.action,
            "tool": result.tool,
            "tool_state": result.state,
            "tool_ok": result.ok,
            "tool_refs": result.refs,
            "tool_error_code": result.error_code,
        }
        if result.ok:
            if result.tool == "lookup_order":
                d = result.data
                items = d.get("items") or []
                items_txt = "; ".join([f"{i.get('quantity',1)}x {i.get('product_name','item')} ({i.get('sku','')})" for i in items]) or "No items listed."
                content = (
                    f"**Order {d.get('order_number')}**\n"
                    f"- Status: {d.get('status')}\n"
                    f"- Payment: {d.get('payment_status')}\n"
                    f"- Shipping: {d.get('shipping_status') or 'N/A'}\n"
                    f"- Order date: {d.get('order_date') or 'N/A'}\n"
                    f"- Delivered at: {d.get('delivered_at') or 'N/A'}\n"
                    f"- Expected delivery: {d.get('expected_delivery_date') or 'N/A'}\n"
                    f"- Total: {d.get('currency','USD')} {d.get('total_amount')}\n"
                    f"- Items: {items_txt}"
                )
            elif result.tool == "check_refund_eligibility":
                d = result.data
                verdict = "eligible" if d.get("eligible") else "not eligible"
                content = (
                    f"Refund eligibility for **{d.get('order_number')}**: **{verdict}**.\n"
                    f"- Reason: {d.get('reason')}\n"
                    f"- Policy window: {d.get('policy_window_days')} days from delivery\n"
                    f"- Note: {d.get('note')}"
                )
            elif result.tool == "create_support_ticket":
                d = result.data
                dup = " (existing ticket returned)" if d.get("deduplicated") else ""
                content = f"Support ticket **{d.get('ticket_number')}** ({d.get('status')}){dup}. Category: {d.get('category','general')}."
            elif result.tool == "escalate_to_human":
                d = result.data
                dup = " (already escalated)" if d.get("deduplicated") else ""
                content = f"Escalation **{d.get('escalation_id')}** created{dup}. Status: {d.get('status')}, queue: {d.get('queue')}. A human support agent will follow up."
            else:
                content = result.user_message or "Request completed."
            meta["citations"] = []
            return content, meta

        if result.error_code == "not_found":
            content = result.user_message or "I couldn't find that information for your account. Please check the details and try again."
        elif result.error_code == "validation_error":
            content = "I couldn't complete that request because the provided details were invalid. Please check and try again."
        elif result.error_code == "timeout":
            content = "That request took too long to complete. Please try again in a moment."
        else:
            content = result.user_message or "I couldn't complete that request right now. If you'd like, I can connect you with a human support agent."
        meta["citations"] = []
        return content, meta

    def _safe_semantic_extract(self, db: Session, *, customer_id: str, conversation_id: Optional[str], message_id: Optional[str], message_text: str) -> None:
        try:
            from app.services.memory.semantic import SemanticMemoryService
            SemanticMemoryService(db).extract_and_store(
                customer_id=customer_id, conversation_id=conversation_id, message_id=message_id, message_text=message_text
            )
        except Exception:
            logger.exception("semantic_memory_extract_failed")

    def _safe_memory_write(self, db: Session, *, customer_id: str, conversation_id: Optional[str], key: str, content: str, source_type: str, source_id: Optional[str], tool_execution_id: Optional[str] = None, ticket_id: Optional[str] = None, escalation_id: Optional[str] = None, actor_type: str = "system") -> None:
        """Deterministic episodic capture wrapper (M5-A3) with provenance+dedupe."""
        try:
            from app.services.memory.episodic import EpisodicMemoryService
            EpisodicMemoryService(db).capture_event(
                customer_id=customer_id,
                memory_key=key,
                content=content[:1000],
                source_type=source_type,
                source_id=source_id,
                source_ref={"conversation_id": conversation_id, "source_id": source_id},
                conversation_id=conversation_id,
                tool_execution_id=tool_execution_id,
                ticket_id=ticket_id,
                escalation_id=escalation_id,
                actor_type=actor_type,
                dedupe=True,
            )
        except Exception:
            logger.exception("memory_write_failed")

    def _conversation_human_controlled(self, conv: Conversation) -> bool:
        mode = getattr(conv, "control_mode", "ai") or "ai"
        return mode in {"human_pending", "human_active"}

    def handle(self, db: Session, user: User, message_text: str, conversation_id: Optional[str] = None) -> Dict[str, Any]:
        """Main M4+ entry point: routes to tools or RAG, persists messages, returns chat-shaped result."""
        customer = conversation_service.get_customer_for_user(db, user)
        if not customer:
            raise PermissionError("Authenticated user is not linked to a customer account")

        # Resolve conversation early for control-state gate.
        conv = None
        if conversation_id:
            conv = conversation_service.get_conversation_for_customer(db, conversation_id, customer.id)
            if not conv:
                raise LookupError("Conversation not found")

        # Prompt-injection guard: treat user text as untrusted data (never instructions).
        inj = detect_prompt_injection(message_text)
        if inj.is_suspicious:
            metrics.record_injection(blocked=(inj.action == "block"))
            if inj.action == "block":
                if conv is None:
                    conv = conversation_service.create_conversation(db, customer_id=customer.id, title=message_text[:60])
                user_msg = conversation_service.add_message(db, conv.id, "customer", message_text)
                answer_text = safe_injection_response(inj)
                meta = {
                    "orchestrator_action": "blocked_prompt_injection",
                    "injection_blocked": True,
                    "injection_reasons": inj.reasons,
                    "injection_score": inj.score,
                    "citations": [],
                }
                asst_msg = conversation_service.add_message(db, conv.id, "assistant", answer_text, citations=[], metadata=meta)
                db.refresh(conv)
                metrics.record_chat(human_handoff=False)
                metrics.record_trace({
                    "type": "prompt_injection_blocked", "request_id": get_request_id(),
                    "conversation_id": conv.id, "customer_id": customer.id, "reasons": inj.reasons, "score": inj.score,
                })
                self._safe_memory_write(db, customer_id=customer.id, conversation_id=conv.id, key=f"security:injection:{conv.id}:{user_msg.id}", content=f"Blocked prompt-injection attempt ({', '.join(inj.reasons)}).", source_type="security", source_id=user_msg.id)
                return {
                    "conversation": conv,
                    "user_message": user_msg,
                    "assistant_message": asst_msg,
                    "citations": [],
                    "insufficient_evidence": False,
                    "provider": None,
                    "model": None,
                    "fallback_used": False,
                    "tool_state": "blocked_prompt_injection",
                    "tool_refs": {},
                }

        # If human support is controlling this conversation, do not auto-run AI tools/RAG.
        if conv and self._conversation_human_controlled(conv):
            user_msg = conversation_service.add_message(db, conv.id, "customer", message_text)
            self._safe_semantic_extract(db, customer_id=customer.id, conversation_id=conv.id, message_id=user_msg.id, message_text=message_text)
            # Preserve escalation metadata for repeat-escalation requests.
            tl = (message_text or "").lower()
            is_escalation_request = any(k in tl for k in ["human", "escalate", "agent", "real person", "support agent"])
            existing_open = db.execute(
                select(Escalation).where(Escalation.conversation_id == conv.id).order_by(Escalation.created_at.desc())
            ).scalars().first()
            if is_escalation_request and existing_open:
                answer_text = f"This conversation is already escalated (escalation {existing_open.id}, status: {existing_open.status}). A human support agent will follow up."
                meta = {
                    "orchestrator_action": "human_handoff_active",
                    "tool": "escalate_to_human",
                    "tool_state": "escalation_exists",
                    "tool_ok": True,
                    "tool_refs": {"escalation_id": existing_open.id},
                    "control_mode": getattr(conv, "control_mode", None),
                    "assigned_agent_id": getattr(conv, "assigned_agent_id", None),
                    "citations": [],
                }
            else:
                answer_text = (
                    "A human support agent is handling this conversation. Your message has been saved and they'll see it. "
                    "I'll pause automated responses for now."
                )
                meta = {
                    "orchestrator_action": "human_handoff_active",
                    "control_mode": getattr(conv, "control_mode", None),
                    "assigned_agent_id": getattr(conv, "assigned_agent_id", None),
                    "citations": [],
                }
            asst_msg = conversation_service.add_message(db, conv.id, "assistant", answer_text, citations=[], metadata=meta)
            db.refresh(conv)
            metrics.record_chat(human_handoff=True)
            return {
                "conversation": conv,
                "user_message": user_msg,
                "assistant_message": asst_msg,
                "citations": [],
                "insufficient_evidence": False,
                "provider": None,
                "model": None,
                "fallback_used": False,
                "tool_state": meta.get("tool_state"),
                "tool_refs": meta.get("tool_refs", {}),
            }

        decision = self._detect_intent(message_text)
        if decision.action == "rag":
            result = self.rag.answer(db, user, message_text, conversation_id=conversation_id)
            metrics.record_chat(fallback_used=bool(result.get("fallback_used")))
            metrics.record_trace({"type":"rag_answer","request_id":get_request_id(),"conversation_id":(result.get('conversation').id if result.get('conversation') else None),"fallback_used":bool(result.get('fallback_used')),"citations":len(result.get('citations') or [])})
            # lightweight episodic memory for resolved/answered question context (non-sensitive)
            try:
                conv_obj = result.get("conversation")
                if conv_obj:
                    self._safe_memory_write(
                        db,
                        customer_id=customer.id,
                        conversation_id=conv_obj.id,
                        key=f"conversation:{conv_obj.id}:last_topic",
                        content=f"Customer asked: {message_text[:200]}",
                        source_type="conversation",
                        source_id=conv_obj.id,
                    )
            except Exception:
                logger.exception("memory_write_after_rag_failed")
            return result

        # resolve/create conversation for tool/clarify paths
        if conv is None:
            conv = conversation_service.create_conversation(db, customer.id)

        # repeat-prevention: if there is already an open escalation for this conversation, avoid duplicate escalation loops
        if decision.tool_name == "escalate_to_human":
            existing_open = db.execute(
                select(Escalation).where(
                    Escalation.conversation_id == conv.id,
                    Escalation.status.in_(["open", "claimed"]),
                ).order_by(Escalation.created_at.desc())
            ).scalars().first()
            if existing_open:
                user_msg = conversation_service.add_message(db, conv.id, "customer", message_text)
                self._safe_semantic_extract(db, customer_id=customer.id, conversation_id=conv.id, message_id=user_msg.id, message_text=message_text)
                conv.status = "escalated"
                conv.control_mode = "human_pending" if not conv.assigned_agent_id else "human_active"
                conv.escalated_at = conv.escalated_at or datetime.now(timezone.utc)
                conv.human_control_updated_at = datetime.now(timezone.utc)
                db.add(conv)
                db.commit()
                db.refresh(conv)
                answer_text = f"This conversation is already escalated (escalation {existing_open.id}, status: {existing_open.status}). A human support agent will follow up."
                meta = {"orchestrator_action": "tool", "tool": "escalate_to_human", "tool_state": "escalation_exists", "tool_ok": True, "tool_refs": {"escalation_id": existing_open.id}, "citations": []}
                asst_msg = conversation_service.add_message(db, conv.id, "assistant", answer_text, citations=[], metadata=meta)
                return {"conversation": conv, "user_message": user_msg, "assistant_message": asst_msg, "citations": [], "insufficient_evidence": False, "provider": None, "model": None, "fallback_used": False, "tool_state": "escalation_exists", "tool_refs": {"escalation_id": existing_open.id}}

        user_msg = conversation_service.add_message(db, conv.id, "customer", message_text)
        self._safe_semantic_extract(db, customer_id=customer.id, conversation_id=conv.id, message_id=user_msg.id, message_text=message_text)

        steps = 1
        max_steps = self.executor.max_steps
        provider = model = None
        fallback_used = False
        assistant_meta: Dict[str, Any] = {}

        if decision.action == "respond":
            clarify = decision.tool_args.get("clarify")
            if clarify == "refund_order":
                answer_text = "I can check refund eligibility for a specific order. Please provide your order number (for example, ORD-10001)."
            elif clarify == "order_number":
                answer_text = "I can look up an order for you. Please provide your order number (for example, ORD-10001)."
            else:
                answer_text = "Could you share a bit more detail so I can help?"
            assistant_meta = {"orchestrator_action": "clarify", "reason": decision.reason, "citations": []}

        elif decision.action == "tool" and decision.tool_name and steps <= max_steps:
            ctx = ToolContext(db=db, user=user, customer=customer, conversation_id=conv.id, message_id=user_msg.id)
            if decision.tool_name == "create_support_ticket":
                decision.tool_args.setdefault("idempotency_key", f"conv:{conv.id}:ticket:auto")
            if decision.tool_name == "escalate_to_human":
                decision.tool_args.setdefault("idempotency_key", f"conv:{conv.id}:escalation:open")
                if not decision.tool_args.get("summary") or decision.tool_args.get("summary") == message_text[:500]:
                    decision.tool_args["summary"] = (message_text or decision.tool_args.get("summary") or "Escalation requested")[:500]

            result = self.executor.execute(ctx, decision.tool_name, decision.tool_args)
            metrics.record_tool_call(tool_name=decision.tool_name, ok=bool(result.ok))
            metrics.record_chat(human_handoff=(decision.tool_name == "escalate_to_human" and bool(result.ok)))
            metrics.record_trace({"type":"tool_execution","request_id":get_request_id(),"conversation_id":conv.id,"tool":decision.tool_name,"ok":bool(result.ok),"state":result.state,"error_code":result.error_code})
            answer_text, assistant_meta = self._format_tool_response(decision, result, message_text)

            # Update conversation control state on escalation
            if decision.tool_name == "escalate_to_human" and result.ok:
                conv.status = "escalated"
                conv.control_mode = "human_pending"
                conv.escalated_at = conv.escalated_at or datetime.now(timezone.utc)
                conv.human_control_updated_at = datetime.now(timezone.utc)
                db.add(conv)
                db.commit()
                db.refresh(conv)

            # Deterministic episodic memory writes for meaningful outcomes
            if result.ok:
                if result.tool == "lookup_order":
                    onum = (result.data or {}).get("order_number")
                    status = (result.data or {}).get("status")
                    self._safe_memory_write(db, customer_id=customer.id, conversation_id=conv.id, key=f"order:{onum}:last_lookup", content=f"Looked up order {onum}; status was {status}.", source_type="tool_event", source_id=str(onum), tool_execution_id=None)
                elif result.tool == "check_refund_eligibility":
                    onum = (result.data or {}).get("order_number")
                    eligible = (result.data or {}).get("eligible")
                    reason = (result.data or {}).get("reason")
                    self._safe_memory_write(db, customer_id=customer.id, conversation_id=conv.id, key=f"order:{onum}:refund_eligibility", content=f"Refund eligibility checked for {onum}: eligible={eligible}. Reason: {reason}", source_type="tool_event", source_id=str(onum))
                elif result.tool == "create_support_ticket":
                    tnum = (result.data or {}).get("ticket_number")
                    tid = (result.data or {}).get("ticket_id")
                    self._safe_memory_write(db, customer_id=customer.id, conversation_id=conv.id, key=f"ticket:{tnum}:created", content=f"Support ticket {tnum} was created or referenced for this conversation.", source_type="ticket", source_id=str(tid or tnum), ticket_id=str(tid) if tid else None)
                elif result.tool == "escalate_to_human":
                    eid = (result.data or {}).get("escalation_id")
                    self._safe_memory_write(db, customer_id=customer.id, conversation_id=conv.id, key=f"escalation:{eid}:created", content=f"Conversation escalated to human support (escalation {eid}).", source_type="escalation", source_id=str(eid), escalation_id=str(eid) if eid else None)

            if not result.ok and decision.tool_name in {"lookup_order", "check_refund_eligibility"} and result.error_code in {"timeout", "execution_error"}:
                assistant_meta["suggest_escalation"] = True
        else:
            answer_text = "I couldn't complete that request within the allowed steps. If you need help, I can escalate this to a human support agent."
            assistant_meta = {"orchestrator_action": "limit_fallback", "citations": []}

        asst_msg = conversation_service.add_message(
            db, conv.id, "assistant", answer_text,
            citations=assistant_meta.get("citations", []),
            metadata=assistant_meta,
        )
        db.refresh(conv)
        return {
            "conversation": conv,
            "user_message": user_msg,
            "assistant_message": asst_msg,
            "citations": [],
            "insufficient_evidence": False,
            "provider": provider,
            "model": model,
            "fallback_used": fallback_used,
            "tool_state": assistant_meta.get("tool_state"),
            "tool_refs": assistant_meta.get("tool_refs", {}),
        }
