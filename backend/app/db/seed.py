"""Seed mock e-commerce data for development/demo (clearly mock, not real integrations)."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.entities import Customer, Order, OrderItem, Product, User


def _now() -> datetime:
    return datetime.now(timezone.utc)


def seed_mock_data_db(db: Session) -> None:
    if db.execute(select(User).where(User.email == "customer@example.com")).scalar_one_or_none():
        return  # already seeded

    # Users (demo credentials)
    admin = User(email="admin@example.com", password_hash=hash_password("AdminPass123!"), full_name="Admin User", role="admin")
    agent = User(email="agent@example.com", password_hash=hash_password("AgentPass123!"), full_name="Support Agent", role="support_agent")
    cust_user1 = User(email="customer@example.com", password_hash=hash_password("CustomerPass123!"), full_name="Alice Customer", role="customer")
    cust_user2 = User(email="bob@example.com", password_hash=hash_password("CustomerPass123!"), full_name="Bob Customer", role="customer")
    db.add_all([admin, agent, cust_user1, cust_user2])
    db.flush()

    customer1 = Customer(user_id=cust_user1.id, external_ref="CUST-1001", phone="+1-555-0101")
    customer2 = Customer(user_id=cust_user2.id, external_ref="CUST-1002", phone="+1-555-0102")
    db.add_all([customer1, customer2])
    db.flush()

    # Products (mock catalog)
    p1 = Product(sku="SKU-ABC123", name="Wireless Headphones", description="Noise-cancelling over-ear headphones", category="Audio", price=Decimal("79.99"))
    p2 = Product(sku="SKU-XYZ789", name="Smart Watch", description="Fitness tracking smart watch", category="Wearables", price=Decimal("129.50"))
    p3 = Product(sku="SKU-HOME001", name="Coffee Maker", description="Programmable drip coffee maker", category="Home", price=Decimal("49.00"))
    db.add_all([p1, p2, p3])
    db.flush()

    # Orders (mock)
    o1 = Order(
        order_number="ORD-10001",
        customer_id=customer1.id,
        status="delivered",
        payment_status="paid",
        order_date=_now() - timedelta(days=10),
        shipping_address="123 Main St, Springfield, USA",
        shipping_status="delivered",
        expected_delivery_date=_now() - timedelta(days=5),
        delivered_at=_now() - timedelta(days=5),
        total_amount=Decimal("79.99"),
        currency="USD",
    )
    o2 = Order(
        order_number="ORD-10002",
        customer_id=customer1.id,
        status="shipped",
        payment_status="paid",
        order_date=_now() - timedelta(days=2),
        shipping_address="123 Main St, Springfield, USA",
        shipping_status="in_transit",
        expected_delivery_date=_now() + timedelta(days=3),
        total_amount=Decimal("129.50"),
        currency="USD",
    )
    o3 = Order(
        order_number="ORD-20001",
        customer_id=customer2.id,
        status="processing",
        payment_status="paid",
        order_date=_now() - timedelta(days=1),
        shipping_address="456 Oak Ave, Shelbyville, USA",
        shipping_status="label_created",
        expected_delivery_date=_now() + timedelta(days=5),
        total_amount=Decimal("49.00"),
        currency="USD",
    )
    db.add_all([o1, o2, o3])
    db.flush()

    db.add_all([
        OrderItem(order_id=o1.id, product_id=p1.id, sku=p1.sku, product_name=p1.name, quantity=1, unit_price=p1.price),
        OrderItem(order_id=o2.id, product_id=p2.id, sku=p2.sku, product_name=p2.name, quantity=1, unit_price=p2.price),
        OrderItem(order_id=o3.id, product_id=p3.id, sku=p3.sku, product_name=p3.name, quantity=1, unit_price=p3.price),
    ])

    db.commit()


def seed_mock_data() -> None:
    db = SessionLocal()
    try:
        seed_mock_data_db(db)
    finally:
        db.close()


if __name__ == "__main__":
    from app.db.init_db import init_db
    init_db()
    seed_mock_data()
    print("Seeded mock data.")


if __name__ == "__main__":
    from app.db.init_db import init_db
    init_db()
    seed_mock_data()
    print("Seeded mock data.")
