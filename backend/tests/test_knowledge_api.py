import io

import pytest

from app.core.config import get_settings
from app.main import SimpleRateLimitMiddleware, app
from app.models.entities import KnowledgeDocument
from app.services.knowledge.bm25_index import tokenize
from app.services.knowledge.embeddings import EmbeddingProvider
from app.services.knowledge.ingestion import IngestionService


@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    # Avoid cross-test login throttling due to in-memory limiter state.
    stack = getattr(app, "middleware_stack", None)
    seen = set()
    while stack is not None and id(stack) not in seen:
        seen.add(id(stack))
        if isinstance(stack, SimpleRateLimitMiddleware):
            stack.reset()
        stack = getattr(stack, "app", None)
    yield
    stack = getattr(app, "middleware_stack", None)
    seen = set()
    while stack is not None and id(stack) not in seen:
        seen.add(id(stack))
        if isinstance(stack, SimpleRateLimitMiddleware):
            stack.reset()
        stack = getattr(stack, "app", None)


class FakeEmbeddingBackend:
    def __init__(self, dim=384):
        self.dim = dim
        self.model_name = "fake-embed-api"

    def encode(self, texts, batch_size=16):
        vecs = []
        for t in texts:
            toks = tokenize(t)
            v = [0.0] * self.dim
            for tok in toks:
                h = sum(ord(c) for c in tok)
                v[h % self.dim] += 1.0
                v[(h * 11) % self.dim] += 0.25
            norm = sum(x * x for x in v) ** 0.5 or 1.0
            vecs.append([x / norm for x in v])
        return vecs

    def get_dimension(self):
        return self.dim


@pytest.fixture()
def knowledge_env(tmp_path, monkeypatch):
    # Isolate indexes and use fake embeddings (no model download/external services)
    monkeypatch.setenv("CHROMA_PERSIST_DIR", str(tmp_path / "chroma"))
    monkeypatch.setenv("BM25_INDEX_PATH", str(tmp_path / "bm25" / "index.pkl"))
    get_settings.cache_clear()

    real_get_instance = EmbeddingProvider.get_instance

    def fake_get_instance(cls=None, backend=None):
        if backend is not None:
            return EmbeddingProvider(backend=backend)
        return EmbeddingProvider(backend=FakeEmbeddingBackend(384), model_name="fake-embed-api")

    monkeypatch.setattr(EmbeddingProvider, "get_instance", classmethod(lambda cls, backend=None: fake_get_instance(cls, backend)))
    EmbeddingProvider._instance = None
    try:
        yield
    finally:
        EmbeddingProvider._instance = None
        monkeypatch.setattr(EmbeddingProvider, "get_instance", real_get_instance)
        get_settings.cache_clear()


def login(client, email, password):
    r = client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["csrf_token"]


def doc_count(db_session):
    return db_session.query(KnowledgeDocument).count()


def create_doc_via_service(db_session, title="SeedDoc", filename="seed.txt", content=b"Seed content SKU-SEED1"):
    svc = IngestionService()
    return svc.ingest_document(db_session, title=title, filename=filename, content=content, content_type="text/plain", approve=True)


def test_admin_knowledge_safe_gets_and_search(client, db_session, knowledge_env):
    csrf = login(client, "admin@example.com", "AdminPass123!")
    create_doc_via_service(db_session, title="APIDoc", filename="apidoc.txt", content=b"Returns within 30 days SKU-API1")

    r = client.get("/admin/knowledge/documents")
    assert r.status_code == 200
    assert "items" in r.json()

    # pick a doc id
    doc_id = r.json()["items"][0]["id"]
    r = client.get(f"/admin/knowledge/documents/{doc_id}")
    assert r.status_code == 200
    assert r.json()["document_id"] == doc_id

    r = client.get("/admin/knowledge/search", params={"q": "SKU-API1", "approved_only": False, "top_k": 5})
    assert r.status_code == 200
    body = r.json()
    assert body["query"] == "SKU-API1"
    assert "results" in body


def test_admin_upload_with_and_without_csrf(client, db_session, knowledge_env):
    csrf = login(client, "admin@example.com", "AdminPass123!")
    before = doc_count(db_session)

    # missing CSRF rejected, no data modified
    r = client.post(
        "/admin/knowledge/documents",
        files={"file": ("nocrsf.txt", b"Policy text", "text/plain")},
        data={"title": "NoCsrf", "approve": "true"},
    )
    assert r.status_code == 403
    assert doc_count(db_session) == before

    # valid CSRF accepted
    r = client.post(
        "/admin/knowledge/documents",
        files={"file": ("ok.txt", b"Return policy 30 days SKU-OK1", "text/plain")},
        data={"title": "OkDoc", "approve": "true"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["document_id"]
    assert body["document_status"] in {"approved", "draft", "failed"}
    assert doc_count(db_session) == before + 1


def test_admin_delete_invalid_and_valid_csrf(client, db_session, knowledge_env):
    csrf = login(client, "admin@example.com", "AdminPass123!")
    doc = create_doc_via_service(db_session, title="DelDoc", filename="del.txt", content=b"Delete me SKU-DEL1")
    before_status = db_session.get(KnowledgeDocument, doc.document.id).status

    r = client.delete(f"/admin/knowledge/documents/{doc.document.id}", headers={"X-CSRF-Token": "bad"})
    assert r.status_code == 403
    db_session.expire_all()
    assert db_session.get(KnowledgeDocument, doc.document.id).status == before_status

    r = client.delete(f"/admin/knowledge/documents/{doc.document.id}", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200
    db_session.expire_all()
    assert db_session.get(KnowledgeDocument, doc.document.id).status == "deleted"


def test_admin_approve_and_reingest_csrf(client, db_session, knowledge_env):
    csrf = login(client, "admin@example.com", "AdminPass123!")
    doc = create_doc_via_service(db_session, title="ApDoc", filename="ap.txt", content=b"Approve flow SKU-AP1")
    doc_id = doc.document.id

    # approve invalid CSRF
    r = client.post(f"/admin/knowledge/documents/{doc_id}/approve", params={"approved": "false"}, headers={"X-CSRF-Token": "bad"})
    assert r.status_code == 403
    db_session.expire_all()
    assert db_session.get(KnowledgeDocument, doc_id).is_approved is True

    # approve valid CSRF
    r = client.post(f"/admin/knowledge/documents/{doc_id}/approve", params={"approved": "false"}, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200
    assert r.json()["is_approved"] is False

    # reingest invalid CSRF
    db_session.expire_all()
    ver_before = db_session.get(KnowledgeDocument, doc_id).version
    r = client.post(f"/admin/knowledge/documents/{doc_id}/reingest", headers={"X-CSRF-Token": "bad"})
    assert r.status_code == 403
    db_session.expire_all()
    assert db_session.get(KnowledgeDocument, doc_id).version == ver_before

    # reingest valid CSRF
    r = client.post(f"/admin/knowledge/documents/{doc_id}/reingest", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200
    assert r.json()["document_id"] == doc_id


def test_admin_rebuild_csrf(client, db_session, knowledge_env):
    csrf = login(client, "admin@example.com", "AdminPass123!")

    r = client.post("/admin/knowledge/rebuild-indexes", headers={"X-CSRF-Token": "bad"})
    assert r.status_code == 403

    r = client.post("/admin/knowledge/rebuild-indexes", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200
    assert "Indexes rebuilt" in r.json().get("detail", "")


@pytest.mark.parametrize("email,password", [
    ("customer@example.com", "CustomerPass123!"),
    ("agent@example.com", "AgentPass123!"),
])
def test_non_admin_roles_rejected_for_admin_operations(client, db_session, knowledge_env, email, password):
    csrf = login(client, email, password)
    doc = create_doc_via_service(db_session, title=f"RoleDoc-{email}", filename="r.txt", content=b"role test")
    doc_id = doc.document.id
    before = doc_count(db_session)

    # upload
    r = client.post(
        "/admin/knowledge/documents",
        files={"file": ("x.txt", b"x", "text/plain")},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 403
    assert doc_count(db_session) == before

    # mutate endpoints
    assert client.post(f"/admin/knowledge/documents/{doc_id}/approve", headers={"X-CSRF-Token": csrf}).status_code == 403
    assert client.post(f"/admin/knowledge/documents/{doc_id}/reingest", headers={"X-CSRF-Token": csrf}).status_code == 403
    assert client.delete(f"/admin/knowledge/documents/{doc_id}", headers={"X-CSRF-Token": csrf}).status_code == 403
    assert client.post("/admin/knowledge/rebuild-indexes", headers={"X-CSRF-Token": csrf}).status_code == 403

    # read endpoints also admin-only by router policy
    assert client.get("/admin/knowledge/documents").status_code == 403
    assert client.get(f"/admin/knowledge/documents/{doc_id}").status_code == 403
    assert client.get("/admin/knowledge/search", params={"q": "x"}).status_code == 403

    db_session.expire_all()
    assert db_session.get(KnowledgeDocument, doc_id).status != "deleted"


def test_unauthenticated_requests_rejected(client, db_session, knowledge_env):
    before = doc_count(db_session)

    # unsafe without auth cookie -> should not be treated as valid cookie-auth; auth dep rejects (401)
    r = client.post("/admin/knowledge/documents", files={"file": ("u.txt", b"u", "text/plain")})
    assert r.status_code == 401
    assert doc_count(db_session) == before

    r = client.post("/admin/knowledge/rebuild-indexes")
    assert r.status_code == 401
    r = client.delete("/admin/knowledge/documents/someid")
    assert r.status_code == 401
    r = client.post("/admin/knowledge/documents/someid/approve")
    assert r.status_code == 401
    r = client.post("/admin/knowledge/documents/someid/reingest")
    assert r.status_code == 401

    # safe GETs unauthenticated
    assert client.get("/admin/knowledge/documents").status_code == 401
    assert client.get("/admin/knowledge/search", params={"q": "x"}).status_code == 401
