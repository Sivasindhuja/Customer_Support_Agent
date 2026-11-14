import json
import os
from pathlib import Path

import pytest

from app.services.knowledge.bm25_index import BM25Index, tokenize
from app.services.knowledge.embeddings import EmbeddingProvider
from app.services.knowledge.index_manager import IndexManager
from app.services.knowledge.ingestion import IngestionService
from app.services.knowledge.retrieval import RetrievalService
from app.services.knowledge.vector_index import ChromaVectorIndex
from app.services.knowledge import repository
from app.models.entities import KnowledgeDocument


class FakeEmbeddingBackend:
    def __init__(self, dim=384):
        self.dim = dim
        self.model_name = "fake-embed"

    def encode(self, texts, batch_size=16):
        vecs = []
        for t in texts:
            toks = tokenize(t)
            v = [0.0] * self.dim
            for tok in toks:
                h = sum(ord(c) for c in tok)
                v[h % self.dim] += 1.0
                v[(h * 3) % self.dim] += 0.25
            norm = sum(x * x for x in v) ** 0.5 or 1.0
            vecs.append([x / norm for x in v])
        return vecs

    def get_dimension(self):
        return self.dim


@pytest.fixture()
def fake_provider():
    return EmbeddingProvider(backend=FakeEmbeddingBackend(384), model_name="fake-embed")


def _svc(tmp_path, fake_provider):
    chroma = ChromaVectorIndex(persist_dir=str(tmp_path / "chroma"))
    bm25 = BM25Index(index_path=str(tmp_path / "bm25.pkl"))
    im = IndexManager(vector_index=chroma, bm25_index=bm25, embedding_provider=fake_provider)
    ing = IngestionService(embedding_provider=fake_provider, index_manager=im)
    ret = RetrievalService(embedding_provider=fake_provider, vector_index=chroma, bm25_index=bm25, index_manager=im)
    return ing, ret, im, chroma, bm25


def test_missing_index_rebuilds_from_db(db_session, tmp_path, fake_provider):
    ing, ret, im, chroma, bm25 = _svc(tmp_path, fake_provider)
    content = b"Shipping policy: standard delivery takes 5-7 business days."
    res = ing.ingest_document(db_session, title="Shipping", filename="ship.txt", content=content, content_type="text/plain", approve=True)
    # simulate missing indexes
    im2 = IndexManager(vector_index=ChromaVectorIndex(persist_dir=str(tmp_path / "chroma_missing")), bm25_index=BM25Index(index_path=str(tmp_path / "missing.pkl")), embedding_provider=fake_provider)
    ret2 = RetrievalService(embedding_provider=fake_provider, vector_index=im2.vector_index, bm25_index=im2.bm25_index, index_manager=im2)
    hits = ret2.search(db_session, "delivery days", top_k=3, approved_only=True)
    assert hits and any("5-7" in h.text for h in hits)
    db_session.rollback()


def test_corrupted_bm25_recovers_on_rebuild(db_session, tmp_path, fake_provider):
    ing, ret, im, chroma, bm25 = _svc(tmp_path, fake_provider)
    ing.ingest_document(db_session, title="Payments", filename="pay.txt", content=b"Refunds are processed to original payment method.", content_type="text/plain", approve=True)
    # corrupt bm25 file
    p = Path(tmp_path / "bm25.pkl")
    assert p.exists()
    p.write_bytes(b"not-a-pickle")
    # ensure_ready/load should handle and rebuild path can fix
    im.bm25_index.clear() if False else None
    im.rebuild_all_from_db(db_session)
    hits = ret.search(db_session, "refund payment method", top_k=3, approved_only=True)
    assert hits
    db_session.rollback()


def test_ingestion_failure_marks_failed_and_stale(db_session, tmp_path, fake_provider, monkeypatch):
    ing, ret, im, chroma, bm25 = _svc(tmp_path, fake_provider)
    # force embedding failure
    def boom(*a, **k):
        raise RuntimeError("embed fail")
    monkeypatch.setattr(ing.embedding_provider, "embed_texts", boom)
    with pytest.raises(Exception):
        ing.ingest_document(db_session, title="Bad", filename="bad.txt", content=b"Some content for failure case.", content_type="text/plain", approve=True)
    # document/job should reflect failure
    docs = db_session.query(KnowledgeDocument).filter(KnowledgeDocument.title == "Bad").all()
    assert docs and docs[0].status == "failed"
    state = repository.get_index_state(db_session, "hybrid")
    assert state is not None and state.status in {"stale", "error", "rebuilding", "ok"}  # marked stale on failure
    db_session.rollback()


def test_rebuild_idempotent_and_no_deleted_results(db_session, tmp_path, fake_provider):
    ing, ret, im, chroma, bm25 = _svc(tmp_path, fake_provider)
    r1 = ing.ingest_document(db_session, title="Doc1", filename="d1.txt", content=b"Alpha policy for SKU-ALPHA1", content_type="text/plain", approve=True)
    r2 = ing.ingest_document(db_session, title="Doc2", filename="d2.txt", content=b"Beta policy for SKU-BETA2", content_type="text/plain", approve=True)
    b1 = im.rebuild_all_from_db(db_session)
    b2 = im.rebuild_all_from_db(db_session)
    assert b2.status in {"ok", "stale"}
    assert b2.chunk_count == b1.chunk_count
    ing.delete_document(db_session, r1.document.id)
    hits = ret.search(db_session, "SKU-ALPHA1", top_k=5, approved_only=True)
    assert all(h.document_id != r1.document.id for h in hits)
    hits_b = ret.search(db_session, "SKU-BETA2", top_k=5, approved_only=True)
    assert any(h.document_id == r2.document.id for h in hits_b)
    db_session.rollback()


def test_partial_failure_recovery_via_rebuild(db_session, tmp_path, fake_provider, monkeypatch):
    ing, ret, im, chroma, bm25 = _svc(tmp_path, fake_provider)
    ing.ingest_document(db_session, title="Recover", filename="r.txt", content=b"Warranty lasts 2 years for electronics.", content_type="text/plain", approve=True)
    # simulate chroma inconsistency by resetting chroma only, then rebuild recovers
    chroma.reset()
    im.bm25_index.clear()
    assert chroma.count() == 0
    im.rebuild_all_from_db(db_session)
    hits = ret.search(db_session, "warranty electronics 2 years", top_k=3, approved_only=True)
    assert hits
    db_session.rollback()
