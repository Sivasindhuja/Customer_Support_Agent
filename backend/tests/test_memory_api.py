from app.services.memory.repository import MemoryRepository
from app.services.memory.types import MemoryCreate, MemoryType, MemoryStatus


def login(client, email, password):
    r = client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["csrf_token"]


def _cust_id(db_session, email):
    from app.models.entities import User, Customer
    user = db_session.query(User).filter(User.email == email).first()
    cust = db_session.query(Customer).filter(Customer.user_id == user.id).first()
    return cust.id


def test_customer_can_list_and_delete_own_memory(client, db_session):
    cid = _cust_id(db_session, "customer@example.com")
    repo = MemoryRepository(db_session)
    rec = repo.create(MemoryCreate(customer_id=cid, memory_type=MemoryType.SEMANTIC, memory_key="pref:test", content="Prefers email.", status=MemoryStatus.ACTIVE, source_type="test", source_id="t1"))

    csrf = login(client, "customer@example.com", "CustomerPass123!")
    r = client.get("/memory/me")
    assert r.status_code == 200
    ids = [i["id"] for i in r.json()["items"]]
    assert rec.id in ids

    # delete requires csrf
    r = client.delete(f"/memory/me/{rec.id}")
    assert r.status_code == 403

    r = client.delete(f"/memory/me/{rec.id}", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200
    r = client.get("/memory/me")
    ids = [i["id"] for i in r.json()["items"]]
    assert rec.id not in ids


def test_customer_cannot_delete_other_customers_memory(client, db_session):
    bob_cid = _cust_id(db_session, "bob@example.com")
    repo = MemoryRepository(db_session)
    rec = repo.create(MemoryCreate(customer_id=bob_cid, memory_type=MemoryType.SEMANTIC, memory_key="pref:test2", content="Prefers phone.", status=MemoryStatus.ACTIVE, source_type="test", source_id="t2"))

    csrf = login(client, "customer@example.com", "CustomerPass123!")
    r = client.delete(f"/memory/me/{rec.id}", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 404
    # still exists for bob
    still = repo.get_by_id_for_customer(rec.id, bob_cid)
    assert still is not None
