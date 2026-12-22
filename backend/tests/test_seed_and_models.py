from sqlalchemy import select

from app.db.base import Base
from app.models.entities import Customer, Order, OrderItem, Product, SupportTicket, User


def test_core_tables_registered():
    tables = set(Base.metadata.tables.keys())
    expected = {
        "users", "customers", "sessions", "products", "orders", "order_items",
        "conversations", "messages", "support_tickets", "escalations",
        "tool_executions", "audit_events", "customer_memory_records",
        "knowledge_documents", "ingestion_jobs", "knowledge_chunks", "index_states",
    }
    assert expected.issubset(tables)


def test_model_relationships_and_constraints(db_session):
    # create minimal valid records
    u = User(email="u1@test.local", password_hash="x", full_name="U1", role="customer")
    db_session.add(u)
    db_session.flush()
    c = Customer(user_id=u.id, external_ref="C1")
    p = Product(sku="SKU-T1", name="Test Product", price=10)
    db_session.add_all([c, p])
    db_session.flush()
    from datetime import datetime, timezone
    o = Order(order_number="ORD-T1", customer_id=c.id, status="placed", payment_status="paid", order_date=datetime.now(timezone.utc), total_amount=10)
    db_session.add(o)
    db_session.flush()
    oi = OrderItem(order_id=o.id, product_id=p.id, sku=p.sku, product_name=p.name, quantity=1, unit_price=10)
    db_session.add(oi)
    db_session.flush()

    assert db_session.get(Customer, c.id).user_id == u.id
    assert db_session.get(Order, o.id).customer_id == c.id
    assert len(db_session.get(Order, o.id).items) == 1
    db_session.rollback()
