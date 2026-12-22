from __future__ import annotations

import json
import logging
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Callable, Dict, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import (
    AuditEvent,
    Conversation,
    Customer,
    Escalation,
    Order,
    SupportTicket,
    ToolExecution,
    User,
)
from app.services.agent.schemas import (
    CheckRefundEligibilityArgs,
    CreateSupportTicketArgs,
    EscalateToHumanArgs,
    LookupOrderArgs,
    ToolResult,
)

logger = logging.getLogger(__name__)

REFUND_WINDOW_DAYS = 30
REFUND_ELIGIBLE_STATUSES = {"delivered"}
REFUND_INELIGIBLE_STATUSES = {"cancelled", "returned"}


def _now():
    return datetime.now(timezone.utc)


def _json(obj: Any) -> str:
    try:
        return json.dumps(obj, default=str)
    except Exception:
        return json.dumps({"unserializable": True})


@dataclass
class ToolContext:
    db: Session
    user: User
    customer: Customer
    conversation_id: Optional[str] = None
    message_id: Optional[str] = None


def _record_audit(ctx: ToolContext, action: str, resource_type: str, resource_id: Optional[str], outcome: str, details: Optional[dict] = None) -> None:
    evt = AuditEvent(
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        outcome=outcome,
        details_json=_json(details or {}),
    )
    ctx.db.add(evt)
    ctx.db.commit()


def _record_tool_execution(ctx: ToolContext, tool_name: str, status: str, args: dict, result: Optional[dict] = None, error: Optional[str] = None, retries: int = 0, latency_ms: Optional[int] = None, idempotency_key: Optional[str] = None) -> None:
    te = ToolExecution(
        conversation_id=ctx.conversation_id,
        message_id=ctx.message_id,
        tool_name=tool_name,
        status=status,
        args_json=_json(args),
        result_json=_json(result) if result is not None else None,
        error_message=error,
        retries=retries,
        latency_ms=latency_ms,
        idempotency_key=idempotency_key,
    )
    ctx.db.add(te)
    ctx.db.commit()


def _get_order_for_customer(ctx: ToolContext, order_number: str) -> Optional[Order]:
    # Server-side isolation: always scope by authenticated customer
    stmt = select(Order).where(Order.order_number == order_number, Order.customer_id == ctx.customer.id)
    return ctx.db.execute(stmt).scalar_one_or_none()


def _order_to_dict(order: Order) -> Dict[str, Any]:
    items = []
    for it in getattr(order, "items", []) or []:
        items.append({
            "sku": it.sku,
            "product_name": it.product_name,
            "quantity": it.quantity,
            "unit_price": float(it.unit_price) if it.unit_price is not None else None,
        })
    return {
        "order_number": order.order_number,
        "status": order.status,
        "payment_status": order.payment_status,
        "order_date": order.order_date.isoformat() if order.order_date else None,
        "delivered_at": order.delivered_at.isoformat() if order.delivered_at else None,
        "expected_delivery_date": order.expected_delivery_date.isoformat() if order.expected_delivery_date else None,
        "shipping_status": order.shipping_status,
        "total_amount": float(order.total_amount) if order.total_amount is not None else None,
        "currency": order.currency,
        "items": items,
    }


def lookup_order(ctx: ToolContext, raw_args: dict) -> ToolResult:
    start = time.perf_counter()
    try:
        args = LookupOrderArgs.model_validate(raw_args)
    except Exception as e:
        _record_tool_execution(ctx, "lookup_order", "error", raw_args, error=str(e))
        _record_audit(ctx, "tool.lookup_order", "order", None, "validation_error", {"error": str(e)})
        return ToolResult(ok=False, tool="lookup_order", error="Invalid arguments", error_code="validation_error")

    order = _get_order_for_customer(ctx, args.order_number)
    latency_ms = int((time.perf_counter() - start) * 1000)
    if not order:
        res = ToolResult(ok=False, tool="lookup_order", error="Order not found for this account", error_code="not_found", state="not_found", user_message=f"I couldn't find order {args.order_number} in your account.")
        _record_tool_execution(ctx, "lookup_order", "denied_or_not_found", args.model_dump(), result=res.model_dump(), latency_ms=latency_ms)
        _record_audit(ctx, "tool.lookup_order", "order", None, "not_found", {"order_number": args.order_number})
        return res

    data = _order_to_dict(order)
    res = ToolResult(ok=True, tool="lookup_order", data=data, state="order_found", refs={"order_number": order.order_number}, user_message=f"Found order {order.order_number} (status: {order.status}).")
    _record_tool_execution(ctx, "lookup_order", "success", args.model_dump(), result=data, latency_ms=latency_ms)
    _record_audit(ctx, "tool.lookup_order", "order", order.id, "success", {"order_number": order.order_number})
    return res


def check_refund_eligibility(ctx: ToolContext, raw_args: dict) -> ToolResult:
    """Deterministic, non-refunding eligibility check."""
    start = time.perf_counter()
    try:
        args = CheckRefundEligibilityArgs.model_validate(raw_args)
    except Exception as e:
        _record_tool_execution(ctx, "check_refund_eligibility", "error", raw_args, error=str(e))
        _record_audit(ctx, "tool.check_refund_eligibility", "order", None, "validation_error", {"error": str(e)})
        return ToolResult(ok=False, tool="check_refund_eligibility", error="Invalid arguments", error_code="validation_error")

    order = _get_order_for_customer(ctx, args.order_number)
    latency_ms = int((time.perf_counter() - start) * 1000)
    if not order:
        res = ToolResult(ok=False, tool="check_refund_eligibility", error="Order not found for this account", error_code="not_found", state="not_found", user_message=f"I couldn't find order {args.order_number} in your account.")
        _record_tool_execution(ctx, "check_refund_eligibility", "denied_or_not_found", args.model_dump(), result=res.model_dump(), latency_ms=latency_ms)
        _record_audit(ctx, "tool.check_refund_eligibility", "order", None, "not_found", {"order_number": args.order_number})
        return res

    now = _now()
    eligible = False
    reason = ""
    if order.status in REFUND_INELIGIBLE_STATUSES:
        reason = f"Order status '{order.status}' is not eligible for refund."
    elif order.status not in REFUND_ELIGIBLE_STATUSES:
        reason = f"Order must be delivered before refund eligibility can be confirmed (current status: {order.status})."
    elif not order.delivered_at:
        reason = "Delivery date is unavailable; refund eligibility cannot be confirmed automatically."
    else:
        delivered = order.delivered_at
        if delivered.tzinfo is None:
            delivered = delivered.replace(tzinfo=timezone.utc)
        days = (now - delivered).days
        if days <= REFUND_WINDOW_DAYS:
            eligible = True
            reason = f"Delivered {days} day(s) ago, within the {REFUND_WINDOW_DAYS}-day refund window."
        else:
            reason = f"Delivered {days} day(s) ago, outside the {REFUND_WINDOW_DAYS}-day refund window."

    data = {
        "order_number": order.order_number,
        "eligible": eligible,
        "reason": reason,
        "policy_window_days": REFUND_WINDOW_DAYS,
        "order_status": order.status,
        "delivered_at": order.delivered_at.isoformat() if order.delivered_at else None,
        "checked_at": now.isoformat(),
        "note": "Eligibility check only; no refund was issued.",
    }
    res = ToolResult(ok=True, tool="check_refund_eligibility", data=data, state="eligibility_checked", refs={"order_number": order.order_number}, user_message=("Eligible for refund (eligibility check only)." if eligible else f"Not eligible: {reason}"))
    _record_tool_execution(ctx, "check_refund_eligibility", "success", args.model_dump(), result=data, latency_ms=latency_ms)
    _record_audit(ctx, "tool.check_refund_eligibility", "order", order.id, "success", {"eligible": eligible, "order_number": order.order_number})
    return res


def _generate_ticket_number() -> str:
    return f"TKT-{uuid.uuid4().hex[:8].upper()}"


def create_support_ticket(ctx: ToolContext, raw_args: dict) -> ToolResult:
    start = time.perf_counter()
    try:
        args = CreateSupportTicketArgs.model_validate(raw_args)
    except Exception as e:
        _record_tool_execution(ctx, "create_support_ticket", "error", raw_args, error=str(e))
        _record_audit(ctx, "tool.create_support_ticket", "support_ticket", None, "validation_error", {"error": str(e)})
        return ToolResult(ok=False, tool="create_support_ticket", error="Invalid arguments", error_code="validation_error")

    # Idempotency/dedup: if key provided and exists for this customer, return existing
    idem = args.idempotency_key or f"conv:{ctx.conversation_id}:ticket:{args.category}:{hash(args.description) & 0xfffffff}"
    existing = ctx.db.execute(
        select(SupportTicket).where(SupportTicket.customer_id == ctx.customer.id, SupportTicket.idempotency_key == idem)
    ).scalar_one_or_none()
    if existing:
        latency_ms = int((time.perf_counter() - start) * 1000)
        data = {"ticket_id": existing.id, "ticket_number": existing.ticket_number, "status": existing.status, "deduplicated": True}
        res = ToolResult(ok=True, tool="create_support_ticket", data=data, state="ticket_exists", refs={"ticket_id": existing.id, "ticket_number": existing.ticket_number}, user_message=f"Support ticket already exists: {existing.ticket_number}.")
        _record_tool_execution(ctx, "create_support_ticket", "success", args.model_dump(), result=data, latency_ms=latency_ms, idempotency_key=idem)
        _record_audit(ctx, "tool.create_support_ticket", "support_ticket", existing.id, "deduplicated", {"ticket_number": existing.ticket_number})
        return res

    order_id = None
    if args.order_number:
        order = _get_order_for_customer(ctx, args.order_number)
        if not order:
            latency_ms = int((time.perf_counter() - start) * 1000)
            res = ToolResult(ok=False, tool="create_support_ticket", error="Order not found for this account", error_code="not_found")
            _record_tool_execution(ctx, "create_support_ticket", "denied_or_not_found", args.model_dump(), result=res.model_dump(), latency_ms=latency_ms)
            return res
        order_id = order.id

    ticket = SupportTicket(
        ticket_number=_generate_ticket_number(),
        conversation_id=ctx.conversation_id,
        customer_id=ctx.customer.id,
        order_id=order_id,
        category=args.category,
        description=args.description,
        status="open",
        idempotency_key=idem,
    )
    ctx.db.add(ticket)
    ctx.db.commit()
    ctx.db.refresh(ticket)

    latency_ms = int((time.perf_counter() - start) * 1000)
    data = {"ticket_id": ticket.id, "ticket_number": ticket.ticket_number, "status": ticket.status, "category": ticket.category, "deduplicated": False}
    res = ToolResult(ok=True, tool="create_support_ticket", data=data, state="ticket_created", refs={"ticket_id": ticket.id, "ticket_number": ticket.ticket_number}, user_message=f"Created support ticket {ticket.ticket_number}.")
    _record_tool_execution(ctx, "create_support_ticket", "success", args.model_dump(), result=data, latency_ms=latency_ms, idempotency_key=idem)
    _record_audit(ctx, "tool.create_support_ticket", "support_ticket", ticket.id, "success", {"ticket_number": ticket.ticket_number})
    return res


def escalate_to_human(ctx: ToolContext, raw_args: dict) -> ToolResult:
    start = time.perf_counter()
    try:
        args = EscalateToHumanArgs.model_validate(raw_args)
    except Exception as e:
        _record_tool_execution(ctx, "escalate_to_human", "error", raw_args, error=str(e))
        _record_audit(ctx, "tool.escalate_to_human", "escalation", None, "validation_error", {"error": str(e)})
        return ToolResult(ok=False, tool="escalate_to_human", error="Invalid arguments", error_code="validation_error")

    if not ctx.conversation_id:
        res = ToolResult(ok=False, tool="escalate_to_human", error="Conversation context required", error_code="validation_error")
        _record_tool_execution(ctx, "escalate_to_human", "error", args.model_dump(), result=res.model_dump())
        return res

    # Verify conversation belongs to customer (server-side isolation)
    conv = ctx.db.execute(select(Conversation).where(Conversation.id == ctx.conversation_id, Conversation.customer_id == ctx.customer.id)).scalar_one_or_none()
    if not conv:
        res = ToolResult(ok=False, tool="escalate_to_human", error="Conversation not found for this account", error_code="not_found")
        _record_tool_execution(ctx, "escalate_to_human", "denied_or_not_found", args.model_dump(), result=res.model_dump())
        _record_audit(ctx, "tool.escalate_to_human", "conversation", ctx.conversation_id, "denied", {})
        return res

    idem = args.idempotency_key or f"conv:{ctx.conversation_id}:escalation:open"
    existing = ctx.db.execute(
        select(Escalation).where(Escalation.conversation_id == ctx.conversation_id, Escalation.idempotency_key == idem)
    ).scalar_one_or_none()
    if existing:
        latency_ms = int((time.perf_counter() - start) * 1000)
        data = {"escalation_id": existing.id, "status": existing.status, "queue": existing.queue, "deduplicated": True}
        res = ToolResult(ok=True, tool="escalate_to_human", data=data, state="escalation_exists", refs={"escalation_id": existing.id}, user_message="This conversation has already been escalated to a human support agent.")
        _record_tool_execution(ctx, "escalate_to_human", "success", args.model_dump(), result=data, latency_ms=latency_ms, idempotency_key=idem)
        _record_audit(ctx, "tool.escalate_to_human", "escalation", existing.id, "deduplicated", {})
        return res

    # validate ticket ownership if provided
    ticket_id = args.ticket_id
    if ticket_id:
        t = ctx.db.get(SupportTicket, ticket_id)
        if not t or t.customer_id != ctx.customer.id:
            res = ToolResult(ok=False, tool="escalate_to_human", error="Ticket not found for this account", error_code="not_found")
            _record_tool_execution(ctx, "escalate_to_human", "denied_or_not_found", args.model_dump(), result=res.model_dump())
            return res

    esc = Escalation(
        conversation_id=ctx.conversation_id,
        ticket_id=ticket_id,
        customer_id=ctx.customer.id,
        reason=args.reason,
        summary=args.summary,
        queue=args.queue,
        status="open",
        context_json=_json({"created_via": "agent_tool", "conversation_id": ctx.conversation_id}),
        idempotency_key=idem,
    )
    ctx.db.add(esc)
    conv.status = "escalated"
    ctx.db.add(conv)
    ctx.db.commit()
    ctx.db.refresh(esc)

    latency_ms = int((time.perf_counter() - start) * 1000)
    data = {"escalation_id": esc.id, "status": esc.status, "queue": esc.queue, "deduplicated": False}
    res = ToolResult(ok=True, tool="escalate_to_human", data=data, state="escalated", refs={"escalation_id": esc.id}, user_message="I've escalated this conversation to a human support agent.")
    _record_tool_execution(ctx, "escalate_to_human", "success", args.model_dump(), result=data, latency_ms=latency_ms, idempotency_key=idem)
    _record_audit(ctx, "tool.escalate_to_human", "escalation", esc.id, "success", {"queue": esc.queue})
    return res


TOOL_HANDLERS: Dict[str, Callable[[ToolContext, dict], ToolResult]] = {
    "lookup_order": lookup_order,
    "check_refund_eligibility": check_refund_eligibility,
    "create_support_ticket": create_support_ticket,
    "escalate_to_human": escalate_to_human,
}