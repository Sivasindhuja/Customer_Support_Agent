import json

import pytest

from app.services.chat.rag_chat import RAGChatService
from app.services.llm.base import LLMResponse


class FakeHit:
    def __init__(self, chunk_id="c1", score=0.9, document_id="d1", chunk_index=0, title="Policy Doc", source_type="txt", text="Returns are accepted within 30 days of delivery."):
        self.chunk_id = chunk_id
        self.score = score
        self.document_id = document_id
        self.chunk_index = chunk_index
        self.title = title
        self.source_type = source_type
        self.text = text
        self.metadata = {}
        self.sources = {"rrf": 0.1}


class FakeRetrieval:
    def __init__(self, results=None):
        self.results = results if results is not None else [FakeHit()]
        self.calls = []

    def search(self, db, query, top_k=5, approved_only=True):
        self.calls.append({"query": query, "top_k": top_k, "approved_only": approved_only})
        return list(self.results)


class FakeLLM:
    def __init__(self, content="You can return items within 30 days of delivery. (Policy Doc)"):
        self.content = content
        self.calls = []

    def generate(self, messages, temperature=None, max_tokens=None):
        self.calls.append(messages)
        return LLMResponse(content=self.content, provider="mock", model="mock-model", fallback_used=False)


def login(client, email, password):
    r = client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["csrf_token"]


@pytest.fixture()
def rag_mocks(monkeypatch):
    retrieval = FakeRetrieval()
    llm = FakeLLM()
    monkeypatch.setattr(RAGChatService, "__init__", lambda self, retrieval_service=None, llm_service=None: setattr(self, "settings", __import__("app.core.config").core.config.get_settings()) or setattr(self, "retrieval", retrieval) or setattr(self, "llm", llm))
    # above trick is messy; do properly
    def init(self, retrieval_service=None, llm_service=None):
        from app.core.config import get_settings
        self.settings = get_settings()
        self.retrieval = retrieval_service or retrieval
        self.llm = llm_service or llm
    monkeypatch.setattr(RAGChatService, "__init__", init)
    return {"retrieval": retrieval, "llm": llm}


def test_customer_chat_grounded_response_with_citations(client, db_session, rag_mocks):
    csrf = login(client, "customer@example.com", "CustomerPass123!")

    r = client.post("/chat", json={"message": "What is the return window?"}, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200, r.text
    body = r.json()

    assert body["conversation"]["id"]
    assert body["user_message"]["role"] == "customer"
    assert body["assistant_message"]["role"] == "assistant"
    assert "30 days" in body["assistant_message"]["content"]
    assert body["citations"] and body["citations"][0]["document_id"] == "d1"
    assert body["assistant_message"]["citations"][0]["chunk_id"] == "c1"
    assert body["insufficient_evidence"] is False
    assert rag_mocks["retrieval"].calls and rag_mocks["retrieval"].calls[0]["approved_only"] is True
    assert rag_mocks["llm"].calls, "LLM should be called"


def test_conversation_continuity_and_history(client, db_session, rag_mocks):
    csrf = login(client, "customer@example.com", "CustomerPass123!")

    r1 = client.post("/chat", json={"message": "Tell me about returns"}, headers={"X-CSRF-Token": csrf})
    assert r1.status_code == 200
    conv_id = r1.json()["conversation"]["id"]

    r2 = client.post("/chat", json={"message": "What about exchanges?", "conversation_id": conv_id}, headers={"X-CSRF-Token": csrf})
    assert r2.status_code == 200
    assert r2.json()["conversation"]["id"] == conv_id

    r_get = client.get(f"/conversations/{conv_id}")
    assert r_get.status_code == 200
    msgs = r_get.json()["messages"]
    assert len(msgs) == 4  # 2 user + 2 assistant
    roles = [m["role"] for m in msgs]
    assert roles == ["customer", "assistant", "customer", "assistant"]

    r_list = client.get("/conversations")
    assert r_list.status_code == 200
    ids = [c["id"] for c in r_list.json()["items"]]
    assert conv_id in ids


def test_insufficient_evidence_behavior(client, db_session, monkeypatch):
    # no retrieval results -> cautious/clarifying response, no citations
    def init(self, retrieval_service=None, llm_service=None):
        from app.core.config import get_settings
        self.settings = get_settings()
        self.retrieval = FakeRetrieval(results=[])
        self.llm = FakeLLM(content="Sure, here is an answer.")  # not hedged
    monkeypatch.setattr(RAGChatService, "__init__", init)

    csrf = login(client, "customer@example.com", "CustomerPass123!")
    r = client.post("/chat", json={"message": "Track my spacecraft launch"}, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["insufficient_evidence"] is True
    assert body["citations"] == []
    assert body["assistant_message"]["citations"] == []
    text = body["assistant_message"]["content"].lower()
    assert ("couldn't find" in text) or ("not enough" in text) or ("clarify" in text) or ("share" in text)


def test_chat_requires_customer_role_and_ownership(client, db_session, rag_mocks):
    # unauthenticated
    r = client.post("/chat", json={"message": "hi"})
    assert r.status_code == 401

    # admin/support cannot use customer chat endpoint
    csrf_admin = login(client, "admin@example.com", "AdminPass123!")
    r = client.post("/chat", json={"message": "hi"}, headers={"X-CSRF-Token": csrf_admin})
    assert r.status_code == 403

    # create conversation as customer 1, try access as customer 2
    csrf1 = login(client, "customer@example.com", "CustomerPass123!")
    r1 = client.post("/chat", json={"message": "hello"}, headers={"X-CSRF-Token": csrf1})
    conv_id = r1.json()["conversation"]["id"]

    csrf2 = login(client, "bob@example.com", "CustomerPass123!")
    r = client.get(f"/conversations/{conv_id}")
    assert r.status_code == 404  # scoped/not found for other customer
    r = client.post("/chat", json={"message": "steal", "conversation_id": conv_id}, headers={"X-CSRF-Token": csrf2})
    assert r.status_code == 404
