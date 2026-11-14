import json
from pathlib import Path

import pytest

from app.services.knowledge.bm25_index import BM25Index, tokenize
from app.services.knowledge.chunking import chunk_text
from app.services.knowledge.embedding_codec import EMBEDDING_FORMAT, decode_embedding, encode_embedding, embedding_config_hash
from app.services.knowledge.embeddings import EmbeddingProvider
from app.services.knowledge.hybrid import rrf_fuse
from app.services.knowledge.index_manager import IndexManager
from app.services.knowledge.ingestion import IngestionService
from app.services.knowledge.retrieval import RetrievalService
from app.services.knowledge.vector_index import ChromaVectorIndex
from app.models.entities import KnowledgeChunk, KnowledgeDocument


class FakeEmbeddingBackend:
    """Deterministic lightweight embeddings for tests (no model download)."""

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
                v[(h * 7) % self.dim] += 0.5
            # simple normalization
            norm = sum(x * x for x in v) ** 0.5 or 1.0
            vecs.append([x / norm for x in v])
        return vecs

    def get_dimension(self):
        return self.dim


@pytest.fixture()
def fake_provider():
    backend = FakeEmbeddingBackend(384)
    provider = EmbeddingProvider(backend=backend, model_name="fake-embed")
    return provider


def test_embedding_codec_roundtrip():
    vec = [0.1, -0.2, 3.5, 0.0]
    blob = encode_embedding(vec)
    out = decode_embedding(blob, dim=4)
    assert len(out) == 4
    assert abs(out[0] - 0.1) < 1e-6 and abs(out[2] - 3.5) < 1e-6
    h = embedding_config_hash("m", 384, 500, 50)
    assert len(h) == 32


def test_bm25_exact_match(tmp_path):
    idx = BM25Index(index_path=str(tmp_path / "bm25.pkl"))
    ids = ["c1", "c2"]
    texts = ["Return policy allows returns within 30 days.", "Product SKU-ABC123 wireless headphones details."]
    metas = [{"document_id": "d1"}, {"document_id": "d2"}]
    idx.build(ids, texts, metas)
    hits = idx.query("SKU-ABC123", top_k=5)
    assert hits and hits[0].chunk_id == "c2"
    # reload
    idx2 = BM25Index(index_path=str(tmp_path / "bm25.pkl"))
    assert idx2.load()
    assert idx2.query("SKU-ABC123", top_k=1)[0].chunk_id == "c2"


def test_rrf_fusion_and_dedup():
    class H: 
        def __init__(self, cid, score):
            self.chunk_id = cid
            self.score = score
    sem = [H("a", 0.9), H("b", 0.8)]
    bm = [H("b", 12.0), H("c", 5.0)]
    fused = rrf_fuse(sem, bm, top_k=3, rrf_k=60)
    ids = [x[0] for x in fused]
    assert "b" in ids and len(ids) == 3
    # b should rank high due to presence in both
    assert ids.index("b") <= 1


def _setup_temp_indexes(tmp_path):
    chroma = ChromaVectorIndex(persist_dir=str(tmp_path / "chroma"))
    bm25 = BM25Index(index_path=str(tmp_path / "bm25.pkl"))
    return chroma, bm25


def test_ingest_retrieve_update_delete_rebuild(db_session, tmp_path, fake_provider):
    chroma, bm25 = _setup_temp_indexes(tmp_path)
    im = IndexManager(vector_index=chroma, bm25_index=bm25, embedding_provider=fake_provider)
    svc = IngestionService(embedding_provider=fake_provider, index_manager=im)
    rs = RetrievalService(embedding_provider=fake_provider, vector_index=chroma, bm25_index=bm25, index_manager=im)

    content = b"Return policy: You can return items within 30 days of delivery. SKU-ABC123 headphones are eligible."
    res = svc.ingest_document(db_session, title="Returns", filename="returns.txt", content=content, content_type="text/plain", approve=True)
    assert res.document.status == "approved"
    assert res.chunk_count >= 1

    # semantic-ish + keyword retrieval
    hits = rs.search(db_session, "How many days to return items?", top_k=5, approved_only=True)
    assert hits, "expected retrieval results"
    assert all(h.chunk_id and h.document_id and h.title for h in hits)
    # exact SKU
    hits_sku = rs.search(db_session, "SKU-ABC123", top_k=5, approved_only=True)
    assert hits_sku and any("SKU-ABC123" in h.text for h in hits_sku)

    # update (re-ingest) changes content
    new_content = b"Return policy updated: Returns accepted within 14 days. SKU-ABC123 headphones included."
    res2 = svc.reingest_document(db_session, res.document.id, approve=True)
    # reingest uses stored original content; to change content simulate by updating doc then reingest
    doc = db_session.get(KnowledgeDocument, res.document.id)
    doc.original_content = new_content
    doc.extracted_text = new_content.decode()
    db_session.add(doc); db_session.commit()
    res2 = svc.reingest_document(db_session, res.document.id, approve=True)
    assert res2.document.version >= 2
    hits2 = rs.search(db_session, "14 days return", top_k=5, approved_only=True)
    assert hits2 and any("14 days" in h.text for h in hits2)
    # old 30 days content should not dominate as stale chunk; ensure no deleted chunks - rebuild replaces

    # delete removes from retrieval
    doc_id = res.document.id
    assert svc.delete_document(db_session, doc_id) is True
    hits3 = rs.search(db_session, "SKU-ABC123", top_k=5, approved_only=True)
    assert all(h.document_id != doc_id for h in hits3)
    db_session.rollback()


def test_approved_only_filtering(db_session, tmp_path, fake_provider):
    chroma, bm25 = _setup_temp_indexes(tmp_path)
    im = IndexManager(vector_index=chroma, bm25_index=bm25, embedding_provider=fake_provider)
    svc = IngestionService(embedding_provider=fake_provider, index_manager=im)
    rs = RetrievalService(embedding_provider=fake_provider, vector_index=chroma, bm25_index=bm25, index_manager=im)

    res = svc.ingest_document(db_session, title="DraftDocUnique991", filename="draft991.txt", content=b"Secret draft ONLY SKU-DRAFT999", content_type="text/plain", approve=False)
    assert res.document.is_approved is False
    hits = rs.search(db_session, "SKU-DRAFT999", top_k=5, approved_only=True)
    assert all("SKU-DRAFT999" not in h.text for h in hits)
    hits_admin = rs.search(db_session, "SKU-DRAFT999", top_k=5, approved_only=False)
    assert any("SKU-DRAFT999" in h.text for h in hits_admin)
    # cleanup to avoid cross-test DB pollution
    svc.delete_document(db_session, res.document.id)
