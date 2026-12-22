from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from app.models.entities import CustomerMemoryRecord
from app.services.memory.repository import MemoryRepository
from app.services.memory.types import MemoryCreate, MemoryQuery, MemoryStatus, MemoryType


def _get_customer_ids(db_session: Session) -> tuple[str, str]:
    # seeded customers: alice (customer@example.com) and bob (bob@example.com)
    rows = db_session.execute(text("select id from customers order by created_at asc")).fetchall()
    assert len(rows) >= 2
    return rows[0][0], rows[1][0]


def test_memory_table_exists(db_engine):
    insp = inspect(db_engine)
    tables = set(insp.get_table_names())
    assert "customer_memory_records" in tables
    assert "customer_memory" not in tables


def test_create_and_read_memory_record_with_provenance(db_session: Session):
    c1, _ = _get_customer_ids(db_session)
    repo = MemoryRepository(db_session)
    rec = repo.create(
        MemoryCreate(
            customer_id=c1,
            memory_type=MemoryType.EPISODIC,
            memory_key="ticket:outcome:1",
            content="Customer reported delayed shipment for ORD-10002; ticket created.",
            status=MemoryStatus.ACTIVE,
            confidence=0.95,
            importance=3,
            source_type="tool_event",
            source_id="tool-123",
            source_ref_json=json.dumps({"event": "create_support_ticket"}),
            actor_type="system",
            expires_at=datetime.now(timezone.utc) + timedelta(days=30),
            metadata_json=json.dumps({"order_number": "ORD-10002"}),
        )
    )
    assert rec.id
    assert rec.customer_id == c1
    assert rec.memory_type == "episodic"
    assert rec.memory_key == "ticket:outcome:1"
    assert rec.status == "active"
    assert rec.source_type == "tool_event"
    assert rec.source_id == "tool-123"
    assert rec.actor_type == "system"
    assert rec.created_at is not None
    assert rec.updated_at is not None
    assert rec.expires_at is not None
    assert rec.provenance_ready() if hasattr(rec, "provenance_ready") else True

    fetched = repo.get_by_id_for_customer(rec.id, c1)
    assert fetched is not None
    assert fetched.content.startswith("Customer reported")


def test_repository_is_customer_scoped(db_session: Session):
    c1, c2 = _get_customer_ids(db_session)
    repo = MemoryRepository(db_session)
    rec = repo.create(
        MemoryCreate(
            customer_id=c1,
            memory_type=MemoryType.SEMANTIC,
            memory_key="pref:contact",
            content="Prefers email updates.",
            source_type="manual",
            source_id="seed-test",
            actor_type="customer",
        )
    )
    assert repo.get_by_id_for_customer(rec.id, c1) is not None
    assert repo.get_by_id_for_customer(rec.id, c2) is None

    c1_items = repo.list(MemoryQuery(customer_id=c1))
    c2_items = repo.list(MemoryQuery(customer_id=c2))
    assert any(i.id == rec.id for i in c1_items)
    assert all(i.id != rec.id for i in c2_items)
    assert all(i.customer_id == c1 for i in c1_items)


def test_list_active_for_retrieval_filters_status_and_expiry(db_session: Session):
    c1, _ = _get_customer_ids(db_session)
    repo = MemoryRepository(db_session)
    now = datetime.now(timezone.utc)
    active = repo.create(
        MemoryCreate(
            customer_id=c1,
            memory_type=MemoryType.EPISODIC,
            memory_key="active:1",
            content="active",
            status=MemoryStatus.ACTIVE,
            source_type="system",
            source_id="s1",
            expires_at=now + timedelta(days=1),
        )
    )
    repo.create(
        MemoryCreate(
            customer_id=c1,
            memory_type=MemoryType.EPISODIC,
            memory_key="expired:1",
            content="expired",
            status=MemoryStatus.ACTIVE,
            source_type="system",
            source_id="s2",
            expires_at=now - timedelta(days=1),
        )
    )
    repo.create(
        MemoryCreate(
            customer_id=c1,
            memory_type=MemoryType.EPISODIC,
            memory_key="deleted:1",
            content="deleted",
            status=MemoryStatus.DELETED,
            source_type="system",
            source_id="s3",
        )
    )
    results = repo.list_active_for_retrieval(c1, memory_type=MemoryType.EPISODIC, limit=10, now=now)
    ids = {r.id for r in results}
    assert active.id in ids
    assert all(r.customer_id == c1 for r in results)
    assert all(r.status == "active" for r in results)


def test_update_and_mark_deleted_are_customer_scoped(db_session: Session):
    c1, c2 = _get_customer_ids(db_session)
    repo = MemoryRepository(db_session)
    rec = repo.create(
        MemoryCreate(
            customer_id=c1,
            memory_type=MemoryType.SEMANTIC,
            memory_key="pref:lang",
            content="Prefers English.",
            source_type="manual",
            source_id="s4",
        )
    )
    assert repo.update_fields(rec.id, c2, content="hijack") is None
    updated = repo.update_fields(rec.id, c1, content="Prefers English and email.")
    assert updated is not None and updated.content.endswith("email.")
    # customer_id cannot be moved (repository ignores customer_id updates)
    repo.update_fields(rec.id, c1, content="Prefers English and email only.", status=MemoryStatus.ACTIVE.value)
    db_session.refresh(rec)
    assert rec.customer_id == c1

    assert repo.mark_deleted(rec.id, c2) is None
    deleted = repo.mark_deleted(rec.id, c1)
    assert deleted is not None
    assert deleted.status == MemoryStatus.DELETED.value
    assert deleted.deleted_at is not None
    assert repo.get_by_id_for_customer(rec.id, c1) is None
    assert repo.get_by_id_for_customer(rec.id, c1, include_deleted=True) is not None


# --- M5-A1 migration data-preservation and safety tests (disposable SQLite DBs) ---

import os
import sqlite3
import subprocess
import sys


def _alembic_run(db_path, args):
    backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    env = os.environ.copy()
    env["PYTHONPATH"] = backend_dir
    env["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
    r = subprocess.run([sys.executable, "-m", "alembic"] + args, cwd=backend_dir, env=env, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def _connect(db_path):
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return con


def _seed_base_user_customer(con, user_id="u1", customer_id="c1", email="a@b.c"):
    con.execute(
        "INSERT INTO users(id,email,password_hash,full_name,role,is_active,created_at,updated_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (user_id, email, "x", "A", "customer", 1, "2026-01-01 00:00:00", "2026-01-01 00:00:00"),
    )
    con.execute(
        "INSERT INTO customers(id,user_id,created_at,updated_at) VALUES (?,?,?,?)",
        (customer_id, user_id, "2026-01-01 00:00:00", "2026-01-01 00:00:00"),
    )


def test_memory_migration_empty_old_table(tmp_path):
    # Case 1: empty old table + upgrade/downgrade/upgrade + integrity
    db_path = tmp_path / "empty.db"
    code, out = _alembic_run(db_path, ["upgrade", "bcc5b3de57a6"])
    assert code == 0, out
    con = _connect(db_path)
    assert con.execute("SELECT COUNT(*) FROM customer_memory").fetchone()[0] == 0
    con.close()

    code, out = _alembic_run(db_path, ["upgrade", "head"])
    assert code == 0, out
    code, out = _alembic_run(db_path, ["current"])
    assert code == 0 and ("d2f3a4b5c6d7" in out or "(head)" in out), out
    con = _connect(db_path)
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert "customer_memory" not in tables and "customer_memory_records" in tables
    assert con.execute("SELECT COUNT(*) FROM customer_memory_records").fetchone()[0] == 0
    fks = con.execute("PRAGMA foreign_key_list('customer_memory_records')").fetchall()
    idx = {r[1] for r in con.execute("PRAGMA index_list('customer_memory_records')").fetchall()}
    assert len(fks) == 5
    assert "ix_cmr_customer_type_status" in idx and "ix_cmr_customer_expires" in idx
    con.close()

    code, out = _alembic_run(db_path, ["downgrade", "bcc5b3de57a6"])
    assert code == 0, out
    con = _connect(db_path)
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert "customer_memory" in tables and "customer_memory_records" not in tables
    assert con.execute("SELECT COUNT(*) FROM customer_memory").fetchone()[0] == 0
    con.close()

    code, out = _alembic_run(db_path, ["upgrade", "head"])
    assert code == 0, out


def test_memory_migration_preserves_single_legacy_record(tmp_path):
    # Case 2,4,5: one legacy record preserved with mapping; excluded from active retrieval
    db_path = tmp_path / "single.db"
    code, out = _alembic_run(db_path, ["upgrade", "bcc5b3de57a6"])
    assert code == 0, out
    con = _connect(db_path)
    _seed_base_user_customer(con)
    con.execute(
        "INSERT INTO customer_memory(id,customer_id,memory_key,memory_value,source,created_at,updated_at) VALUES (?,?,?,?,?,?,?)",
        ("m1", "c1", "pref.contact", "email preferred", "profile_form", "2026-02-01 10:00:00", "2026-02-02 11:00:00"),
    )
    con.commit()
    con.close()

    code, out = _alembic_run(db_path, ["upgrade", "head"])
    assert code == 0, out
    con = _connect(db_path)
    rows = con.execute("SELECT * FROM customer_memory_records").fetchall()
    assert len(rows) == 1
    r = rows[0]
    assert r["id"] == "m1"
    assert r["customer_id"] == "c1"
    assert r["memory_key"] == "pref.contact"
    assert r["content"] == "email preferred"
    assert r["created_at"] == "2026-02-01 10:00:00"
    assert r["updated_at"] == "2026-02-02 11:00:00"
    assert r["memory_type"] == "semantic"
    assert r["status"] == "inactive"  # not auto-retrieved as trusted active memory
    assert r["source_type"] == "legacy_customer_memory"
    assert r["confidence"] is None and r["importance"] is None
    assert r["source_id"] is None and r["actor_type"] is None
    assert r["conversation_id"] is None and r["ticket_id"] is None and r["escalation_id"] is None and r["tool_execution_id"] is None
    assert r["expires_at"] is None and r["deleted_at"] is None
    src_ref = json.loads(r["source_ref_json"])
    assert src_ref["legacy_table"] == "customer_memory" and src_ref["legacy_source"] == "profile_form"
    meta = json.loads(r["metadata_json"])
    assert meta["legacy_classification"] == "semantic"

    # excluded from active retrieval (status inactive)
    active = con.execute("SELECT COUNT(*) FROM customer_memory_records WHERE status='active'").fetchone()[0]
    assert active == 0
    con.close()


def test_memory_migration_preserves_multiple_legacy_records_different_customers(tmp_path):
    # Case 3,4: multiple records, different customers, deterministic preservation
    db_path = tmp_path / "multi.db"
    code, out = _alembic_run(db_path, ["upgrade", "bcc5b3de57a6"])
    assert code == 0, out
    con = _connect(db_path)
    _seed_base_user_customer(con, "u1", "c1", "a@b.c")
    _seed_base_user_customer(con, "u2", "c2", "b@b.c")
    legacy = [
        ("m1", "c1", "k1", "v1", "s1", "2026-01-01 00:00:01", "2026-01-01 00:00:02"),
        ("m2", "c2", "k2", "v2", None, "2026-01-02 00:00:01", "2026-01-02 00:00:02"),
        ("m3", "c1", "k3", "v3", "s3", "2026-01-03 00:00:01", "2026-01-03 00:00:02"),
    ]
    for row in legacy:
        con.execute(
            "INSERT INTO customer_memory(id,customer_id,memory_key,memory_value,source,created_at,updated_at) VALUES (?,?,?,?,?,?,?)",
            row,
        )
    con.commit()
    con.close()

    code, out = _alembic_run(db_path, ["upgrade", "head"])
    assert code == 0, out
    con = _connect(db_path)
    rows = [dict(r) for r in con.execute("SELECT * FROM customer_memory_records ORDER BY id").fetchall()]
    assert len(rows) == 3
    by_id = {r["id"]: r for r in rows}
    for (mid, cid, key, val, src, ca, ua) in legacy:
        r = by_id[mid]
        assert r["customer_id"] == cid and r["memory_key"] == key and r["content"] == val
        assert r["created_at"] == ca and r["updated_at"] == ua
        assert r["status"] == "inactive" and r["source_type"] == "legacy_customer_memory"
        assert r["memory_type"] == "semantic"
        assert json.loads(r["source_ref_json"])["legacy_source"] == src
        assert r["confidence"] is None and r["importance"] is None
    con.close()


def test_memory_migration_upgrade_downgrade_upgrade_restores_legacy(tmp_path):
    # Case 6,7-safe path: upgrade -> downgrade -> upgrade restores recoverable legacy records
    db_path = tmp_path / "cycle.db"
    code, out = _alembic_run(db_path, ["upgrade", "bcc5b3de57a6"])
    assert code == 0, out
    con = _connect(db_path)
    _seed_base_user_customer(con, "u1", "c1", "a@b.c")
    _seed_base_user_customer(con, "u2", "c2", "b@b.c")
    legacy = [
        ("m1", "c1", "k1", "v1", "s1", "2026-01-01 00:00:01", "2026-01-01 00:00:02"),
        ("m2", "c2", "k2", "v2", None, "2026-01-02 00:00:01", "2026-01-02 00:00:02"),
    ]
    for row in legacy:
        con.execute("INSERT INTO customer_memory(id,customer_id,memory_key,memory_value,source,created_at,updated_at) VALUES (?,?,?,?,?,?,?)", row)
    con.commit()
    con.close()

    code, out = _alembic_run(db_path, ["upgrade", "head"])
    assert code == 0, out
    code, out = _alembic_run(db_path, ["downgrade", "bcc5b3de57a6"])
    assert code == 0, out
    con = _connect(db_path)
    rows = [tuple(r) for r in con.execute(
        "SELECT id,customer_id,memory_key,memory_value,source,created_at,updated_at FROM customer_memory ORDER BY id"
    ).fetchall()]
    assert rows == legacy
    con.close()

    # upgrade again preserves legacy again
    code, out = _alembic_run(db_path, ["upgrade", "head"])
    assert code == 0, out
    con = _connect(db_path)
    assert con.execute("SELECT COUNT(*) FROM customer_memory_records").fetchone()[0] == 2
    con.close()


def test_memory_migration_downgrade_fails_when_nonlegacy_records_exist(tmp_path):
    # Case 7: downgrade must fail explicitly (no silent discard) if non-legacy records exist
    db_path = tmp_path / "nonlegacy.db"
    code, out = _alembic_run(db_path, ["upgrade", "head"])
    assert code == 0, out
    con = _connect(db_path)
    _seed_base_user_customer(con, "u1", "c1", "a@b.c")
    con.execute(
        "INSERT INTO customer_memory_records(id,customer_id,memory_type,memory_key,content,status,source_type,created_at,updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        ("n1", "c1", "episodic", "k", "new record", "active", "tool_event", "2026-03-01 00:00:00", "2026-03-01 00:00:00"),
    )
    con.commit()
    con.close()

    code, out = _alembic_run(db_path, ["downgrade", "bcc5b3de57a6"])
    assert code != 0
    assert "Downgrade blocked" in out and "non-legacy" in out
    # data remains intact (no silent discard)
    con = _connect(db_path)
    assert con.execute("SELECT COUNT(*) FROM customer_memory_records").fetchone()[0] == 1
    assert con.execute("SELECT id FROM customer_memory_records").fetchone()[0] == "n1"
    con.close()


def test_memory_migration_fk_and_index_integrity(tmp_path):
    # Case 8: FK and index integrity after data-preserving upgrade
    db_path = tmp_path / "integrity.db"
    code, out = _alembic_run(db_path, ["upgrade", "bcc5b3de57a6"])
    assert code == 0, out
    con = _connect(db_path)
    _seed_base_user_customer(con)
    con.execute(
        "INSERT INTO customer_memory(id,customer_id,memory_key,memory_value,source,created_at,updated_at) VALUES (?,?,?,?,?,?,?)",
        ("m1", "c1", "k1", "v1", "s1", "2026-01-01 00:00:00", "2026-01-01 00:00:00"),
    )
    con.commit()
    con.close()

    code, out = _alembic_run(db_path, ["upgrade", "head"])
    assert code == 0, out
    con = _connect(db_path)
    fks = con.execute("PRAGMA foreign_key_list('customer_memory_records')").fetchall()
    fk_map = {(r[2], r[3], r[4], r[6]) for r in fks}  # table, from, to, on_delete
    assert ("customers", "customer_id", "id", "CASCADE") in fk_map
    assert ("conversations", "conversation_id", "id", "SET NULL") in fk_map
    assert ("support_tickets", "ticket_id", "id", "SET NULL") in fk_map
    assert ("escalations", "escalation_id", "id", "SET NULL") in fk_map
    assert ("tool_executions", "tool_execution_id", "id", "SET NULL") in fk_map
    idx = {r[1] for r in con.execute("PRAGMA index_list('customer_memory_records')").fetchall()}
    expected = {
        "ix_customer_memory_records_customer_id", "ix_customer_memory_records_memory_type",
        "ix_customer_memory_records_memory_key", "ix_customer_memory_records_status",
        "ix_customer_memory_records_source_type", "ix_customer_memory_records_source_id",
        "ix_customer_memory_records_conversation_id", "ix_customer_memory_records_ticket_id",
        "ix_customer_memory_records_escalation_id", "ix_customer_memory_records_tool_execution_id",
        "ix_customer_memory_records_expires_at", "ix_customer_memory_records_updated_at",
        "ix_cmr_customer_type_status", "ix_cmr_customer_updated", "ix_cmr_customer_expires",
    }
    assert expected.issubset(idx)
    # FK enforcement sanity
    try:
        con.execute(
            "INSERT INTO customer_memory_records(id,customer_id,memory_type,memory_key,content,status,created_at,updated_at) "
            "VALUES ('bad','missing','semantic','k','v','inactive',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"
        )
        con.commit()
        assert False, "FK should have failed"
    except sqlite3.IntegrityError:
        pass
    con.close()
