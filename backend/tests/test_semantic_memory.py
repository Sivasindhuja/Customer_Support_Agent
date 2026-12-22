from app.models.entities import User, Customer
from app.services.memory.semantic import SemanticMemoryService


def _cust(db_session, email="customer@example.com"):
    user = db_session.query(User).filter(User.email == email).first()
    cust = db_session.query(Customer).filter(Customer.user_id == user.id).first()
    return cust


def test_extracts_and_stores_allowlisted_contact_preference(db_session):
    cust = _cust(db_session)
    svc = SemanticMemoryService(db_session)
    stored = svc.extract_and_store(customer_id=cust.id, conversation_id=None, message_id=None, message_text="I prefer email updates please.")
    assert len(stored) >= 1
    rec = stored[0]
    assert rec.memory_type == "semantic"
    assert rec.memory_key == "pref:contact_method"
    assert "email" in rec.content.lower()
    assert rec.status == "active"
    assert rec.source_type == "conversation_message"


def test_rejects_sensitive_content(db_session):
    cust = _cust(db_session)
    svc = SemanticMemoryService(db_session)
    stored = svc.extract_and_store(customer_id=cust.id, conversation_id=None, message_id=None, message_text="I prefer email, my password is hunter2")
    assert stored == []
    stored2 = svc.extract_and_store(customer_id=cust.id, conversation_id=None, message_id=None, message_text="My card number is 4111111111111111 and I prefer email")
    assert stored2 == []


def test_non_allowlisted_or_no_match_not_stored(db_session):
    cust = _cust(db_session)
    svc = SemanticMemoryService(db_session)
    stored = svc.extract_and_store(customer_id=cust.id, conversation_id=None, message_id=None, message_text="Where is my order?")
    assert stored == []


def test_conflict_updates_same_semantic_key(db_session):
    cust = _cust(db_session)
    svc = SemanticMemoryService(db_session)
    svc.extract_and_store(customer_id=cust.id, conversation_id=None, message_id=None, message_text="I prefer email updates")
    svc.extract_and_store(customer_id=cust.id, conversation_id=None, message_id=None, message_text="Please call me, I prefer phone")
    rows = svc.list_active_semantic(customer_id=cust.id, limit=50)
    contact = [r for r in rows if r.memory_key == "pref:contact_method"]
    assert len(contact) == 1
    assert "phone" in contact[0].content.lower()


def test_semantic_memory_scoped_by_customer(db_session):
    c1 = _cust(db_session, "customer@example.com")
    c2 = _cust(db_session, "bob@example.com")
    svc = SemanticMemoryService(db_session)
    svc.extract_and_store(customer_id=c1.id, conversation_id=None, message_id=None, message_text="I prefer email")
    c1_rows = svc.list_active_semantic(customer_id=c1.id, limit=50)
    c2_rows = svc.list_active_semantic(customer_id=c2.id, limit=50)
    assert any(r.customer_id == c1.id for r in c1_rows)
    assert all(r.customer_id == c2.id for r in c2_rows)
    assert not any(r.customer_id == c1.id for r in c2_rows)
