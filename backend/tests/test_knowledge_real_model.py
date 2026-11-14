import os
import time
import tracemalloc

import pytest

from app.services.knowledge.chunking import chunk_text
from app.services.knowledge.embedding_codec import decode_embedding, encode_embedding
from app.services.knowledge.embeddings import EmbeddingProvider
from app.services.knowledge.index_manager import IndexManager
from app.services.knowledge.ingestion import IngestionService
from app.services.knowledge.retrieval import RetrievalService
from app.services.knowledge.vector_index import ChromaVectorIndex
from app.services.knowledge.bm25_index import BM25Index


RUN_REAL = os.getenv("RUN_REAL_MODEL_TESTS", "1").lower() in {"1", "true", "yes"}

pytestmark = pytest.mark.skipif(not RUN_REAL, reason="Real model tests disabled (set RUN_REAL_MODEL_TESTS=1)")


def _svc_real(tmp_path):
    # use real provider (lazy loads actual model)
    EmbeddingProvider.reset_instance()
    provider = EmbeddingProvider.get_instance()  # real backend
    chroma = ChromaVectorIndex(persist_dir=str(tmp_path / "chroma_real"))
    bm25 = BM25Index(index_path=str(tmp_path / "bm25_real.pkl"))
    im = IndexManager(vector_index=chroma, bm25_index=bm25, embedding_provider=provider)
    ing = IngestionService(embedding_provider=provider, index_manager=im)
    ret = RetrievalService(embedding_provider=provider, vector_index=chroma, bm25_index=bm25, index_manager=im)
    return provider, ing, ret, im


def test_real_model_end_to_end(db_session, tmp_path):
    """Real-model integration test (executed): load, 384-dim, index, retrieve, cached load, resource notes."""
    tracemalloc.start()
    t0 = time.perf_counter()
    provider, ing, ret, im = _svc_real(tmp_path)

    # load and encode
    t_load0 = time.perf_counter()
    vecs = provider.embed_texts(["test sentence for embedding dimension"], batch_size=8)
    t_load1 = time.perf_counter()
    assert provider.is_loaded is True
    info = provider.info()
    assert info.dimension == 384, f"expected 384 dims, got {info.dimension}"
    assert len(vecs[0]) == 384

    # cached loading: second call should not recreate backend (no reload)
    backend_id = id(provider._backend)
    _ = provider.embed_texts(["another sentence"])
    assert id(provider._backend) == backend_id

    # ingest and retrieve actual docs
    doc = b"""Returns & Refunds Policy
Customers may return most items within 30 days of delivery for a full refund.
To start a return, contact support with your order number.
Shipping fees are non-refundable unless the item arrived damaged.
Product SKU-ABC123 Wireless Headphones are eligible for return within 30 days.
"""
    t_ing0 = time.perf_counter()
    res = ing.ingest_document(db_session, title="Returns Policy", filename="returns.md", content=doc, content_type="text/markdown", approve=True)
    t_ing1 = time.perf_counter()
    assert res.chunk_count >= 1

    t_q0 = time.perf_counter()
    hits = ret.search(db_session, "How long do I have to return headphones?", top_k=3, approved_only=True)
    t_q1 = time.perf_counter()
    assert hits, "expected relevant results from real model retrieval"
    joined = "\n".join(h.text for h in hits)
    assert ("30" in joined) or ("return" in joined.lower())

    current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    metrics = {
        "model_load_and_first_embed_s": round(t_load1 - t_load0, 4),
        "ingest_s": round(t_ing1 - t_ing0, 4),
        "query_s": round(t_q1 - t_q0, 4),
        "tracemalloc_current_mb": round(current / (1024 * 1024), 2),
        "tracemalloc_peak_mb": round(peak / (1024 * 1024), 2),
        "embedding_dim": info.dimension,
        "chunk_count": res.chunk_count,
    }
    # persist metrics for reporting
    out = tmp_path / "real_model_metrics.json"
    import json
    out.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print("REAL_MODEL_METRICS", json.dumps(metrics))
    db_session.rollback()
