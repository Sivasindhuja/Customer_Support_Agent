import json
from sqlalchemy import select

from app.models.entities import Conversation, Customer, Escalation, SupportTicket, User
from app.services.memory.episodic import EpisodicMemoryService
from app.services.memory.types import MemoryStatus, MemoryType


def _customer(db_session, email="customer@example.com"):
    user = db_session.query(User).filter(User.email == email).first()
    assert user is not None
    cust = db_session.query(Customer).filter(Customer.user_id == user.id).first()
    assert cust is not None
    return cust


def test_capture_event_persists_provenance_and_is_deduped(db_session):
    cust = _customer(db_session)
    svc = EpisodicMemoryService(db_session)

    r1 = svc.capture_event(
        customer_id=cust.id,
        memory_key="order:ORD-90001:last_lookup",
        content="Looked up order ORD-90001; status was delivered.",
        source_type="tool_event",
        source_id="ORD-90001",
        source_ref={"tool_name": "lookup_order"},
        actor_type="system",
        metadata={"order_number": "ORD-90001"},
    )
    assert r1.created is True
    rec = r1.record
    assert rec.customer_id == cust.id
    assert rec.memory_type == MemoryType.EPISODIC.value
    assert rec.status == MemoryStatus.ACTIVE.value
    assert rec.source_type == "tool_event"
    assert rec.source_id == "ORD-90001"
    assert rec.actor_type == "system"
    assert json.loads(rec.source_ref_json)["tool_name"] == "lookup_order"
    assert rec.created_at is not None
    assert rec.updated_at is not None

    # same deterministic identity => dedupe/update, no duplicate
    r2 = svc.capture_event(
        customer_id=cust.id,
        memory_key="order:ORD-90001:last_lookup",
        content="Looked up order ORD-90001; status was refunded.",
        source_type="tool_event",
        source_id="ORD-90001",
        source_ref={"tool_name": "lookup_order"},
        actor_type="system",
    )
    assert r2.created is False
    assert r2.record.id == rec.id
    assert "refunded" in r2.record.content

    rows = svc.list_recent_for_customer(customer_id=cust.id, limit=50)
    matches = [r for r in rows if r.memory_key == "order:ORD-90001:last_lookup" and r.source_type == "tool_event" and r.source_id == "ORD-90001"]
    assert len(matches) == 1


def test_episodic_retrieval_is_customer_scoped(db_session):
    c1 = _customer(db_session, "customer@example.com")
    c2 = _customer(db_session, "bob@example.com")
    svc = EpisodicMemoryService(db_session)

    svc.capture_event(customer_id=c1.id, memory_key="ticket:TKT-1:created", content="Ticket TKT-1 created", source_type="ticket", source_id="t1")
    svc.capture_event(customer_id=c2.id, memory_key="ticket:TKT-2:created", content="Ticket TKT-2 created", source_type="ticket", source_id="t2")

    c1_rows = svc.list_recent_for_customer(customer_id=c1.id, limit=50)
    c2_rows = svc.list_recent_for_customer(customer_id=c2.id, limit=50)
    assert any(r.content == "Ticket TKT-1 created" for r in c1_rows)
    assert all(r.customer_id == c1.id for r in c1_rows)
    assert any(r.content == "Ticket TKT-2 created" for r in c2_rows)
    assert all(r.customer_id == c2.id for r in c2_rows)
    assert all(r.content != "Ticket TKT-2 created" for r in c1_rows)


def test_repeat_prevention_signals_from_source_of_truth(db_session):
    cust = _customer(db_session)
    # create conversation
    conv = Conversation(customer_id=cust.id, title="Escalation signal test", status="escalated", control_mode="human_pending")
    db_session.add(conv)
    db_session.commit()
    db_session.refresh(conv)

    svc = EpisodicMemoryService(db_session)
    assert svc.has_open_escalation_signal(customer_id=cust.id, conversation_id=conv.id) is False
    assert svc.has_open_ticket_signal(customer_id=cust.id, conversation_id=conv.id) is False

    esc = Escalation(conversation_id=conv.id, customer_id=cust.id, reason="test", summary="test summary", status="open")
    t = SupportTicket(ticket_number="TKT-SIGNAL-1", customer_id=cust.id, conversation_id=conv.id, category="other", description="d", status="open")
    db_session.add(esc)
    db_session.add(t)
    db_session.commit()

    assert svc.has_open_escalation_signal(customer_id=cust.id, conversation_id=conv.id) is True
    assert svc.has_open_ticket_signal(customer_id=cust.id, conversation_id=conv.id) is True


def test_tool_and_human_capture_helpers(db_session):
    cust = _customer(db_session)
    svc = EpisodicMemoryService(db_session)

    tool = svc.capture_tool_outcome(
        customer_id=cust.id,
        conversation_id=None,
        tool_name="lookup_order",
        outcome="success",
        summary="Looked up order ORD-90001; status delivered.",
        source_id="ORD-90001",
        refs={"order_number": "ORD-90001"},
    )
    assert tool.created is True
    assert tool.record.memory_key.startswith("tool:lookup_order:success:")

    human = svc.capture_human_action(
        customer_id=cust.id,
        conversation_id="conv-x",
        action="resolve",
        summary="Conversation resolved by agent.",
        actor_user_id="agent-1",
        source_id="conv-x",
    )
    assert human.created is True
    assert human.record.source_type == "human_action"
    assert human.record.actor_type == "support_agent"
