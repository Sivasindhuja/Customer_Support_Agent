import json
import math
from pathlib import Path

import pytest

from app.services.knowledge.bm25_index import BM25Index, tokenize
from app.services.knowledge.embeddings import EmbeddingProvider
from app.services.knowledge.index_manager import IndexManager
from app.services.knowledge.ingestion import IngestionService
from app.services.knowledge.retrieval import RetrievalService
from app.services.knowledge.vector_index import ChromaVectorIndex


class FakeEmbeddingBackend:
    def __init__(self, dim=384):
        self.dim = dim
        self.model_name = "fake-embed-eval"

    def encode(self, texts, batch_size=16):
        vecs = []
        for t in texts:
            toks = tokenize(t.lower())
            v = [0.0] * self.dim
            for i, tok in enumerate(toks):
                h = sum(ord(c) for c in tok) + i
                v[h % self.dim] += 1.0
                v[(h * 13) % self.dim] += 0.3
            norm = math.sqrt(sum(x * x for x in v)) or 1.0
            vecs.append([x / norm for x in v])
        return vecs

    def get_dimension(self):
        return self.dim


CORPUS = [
    ("Returns Policy", "returns.md", b"Customers can return most items within 30 days of delivery. Refunds are issued to the original payment method within 5-7 business days after inspection."),
    ("Shipping Policy", "shipping.md", b"Standard shipping takes 5-7 business days. Express shipping takes 2-3 business days. Tracking is provided after dispatch."),
    ("Product Catalog", "catalog.txt", b"SKU-ABC123 Wireless Headphones - noise cancelling over-ear headphones. SKU-XYZ789 Smart Watch - fitness tracking wearable. SKU-HOME001 Coffee Maker - programmable drip machine."),
    ("Payments FAQ", "payments.md", b"We accept credit cards, debit cards, and PayPal. If a payment fails, verify billing details or contact your bank."),
]

# (query, expected_substrings_any, expect_no_results)
EVAL_CASES = [
    ("How many days do I have to return an item?", ["30 days", "return"], False),  # semantic/policy
    ("SKU-ABC123", ["SKU-ABC123", "Headphones"], False),  # exact SKU
    ("express shipping time", ["2-3", "Express"], False),  # keyword/policy
    ("What payment methods are accepted?", ["credit", "PayPal", "debit"], False),  # semantic
    ("track my spacecraft launch", [], True),  # no relevant doc
]


def _metrics(results_by_q):
    # results_by_q: list of (retrieved_texts, relevant_fn_or_none, expect_no)
    recalls, mrrs, precisions = [], [], []
    for texts, relevant_fn, expect_no in results_by_q:
        if expect_no:
            # success if no relevant results; treat as pass when empty or non-matching - measure separately
            recalls.append(1.0 if len(texts) == 0 else 0.0)
            precisions.append(1.0 if len(texts) == 0 else 0.0)
            mrrs.append(1.0 if len(texts) == 0 else 0.0)
            continue
        rel_flags = [1 if relevant_fn(t) else 0 for t in texts]
        hit = 1.0 if any(rel_flags) else 0.0
        recalls.append(hit)
        rr = 0.0
        for i, r in enumerate(rel_flags, start=1):
            if r:
                rr = 1.0 / i
                break
        mrrs.append(rr)
        precisions.append(sum(rel_flags) / len(rel_flags) if rel_flags else 0.0)
    def avg(xs): return sum(xs) / len(xs) if xs else 0.0
    return {"Recall@K": round(avg(recalls), 4), "MRR": round(avg(mrrs), 4), "Precision@K": round(avg(precisions), 4)}


@pytest.fixture()
def eval_setup(db_session, tmp_path):
    provider = EmbeddingProvider(backend=FakeEmbeddingBackend(384), model_name="fake-embed-eval")
    chroma = ChromaVectorIndex(persist_dir=str(tmp_path / "chroma_eval"))
    bm25 = BM25Index(index_path=str(tmp_path / "bm25_eval.pkl"))
    im = IndexManager(vector_index=chroma, bm25_index=bm25, embedding_provider=provider)
    ing = IngestionService(embedding_provider=provider, index_manager=im)
    ret = RetrievalService(embedding_provider=provider, vector_index=chroma, bm25_index=bm25, index_manager=im)
    for title, fname, content in CORPUS:
        ing.ingest_document(db_session, title=title, filename=fname, content=content, content_type="text/markdown" if fname.endswith('.md') else "text/plain", approve=True)
    # duplicate/overlapping case: ingest overlapping doc
    ing.ingest_document(db_session, title="Returns Duplicate", filename="returns_dup.md", content=b"Customers can return most items within 30 days of delivery. Return window is 30 days.", content_type="text/markdown", approve=True)
    return ret


def test_retrieval_evaluation_metrics(db_session, eval_setup, tmp_path):
    ret = eval_setup
    results_by_q = []
    for q, expected_subs, expect_no in EVAL_CASES:
        hits = ret.search(db_session, q, top_k=5, approved_only=True)
        texts = [h.text for h in hits]
        if expect_no:
            relevant_fn = lambda t: False
        else:
            relevant_fn = lambda t, subs=expected_subs: any(s.lower() in t.lower() for s in subs)
        results_by_q.append((texts, relevant_fn, expect_no))
        # basic sanity assertions (measured evidence)
        if not expect_no:
            assert texts, f"expected results for: {q}"

    metrics = _metrics(results_by_q)
    # duplicate/overlapping check: results should be deduped by chunk
    dup_hits = ret.search(db_session, "30 days return window", top_k=10, approved_only=True)
    chunk_ids = [h.chunk_id for h in dup_hits]
    assert len(chunk_ids) == len(set(chunk_ids)), "duplicate chunk results found"

    out = {
        "metrics": metrics,
        "cases": [
            {"query": EVAL_CASES[i][0], "expect_no_results": EVAL_CASES[i][2], "retrieved_count": len(results_by_q[i][0]), "top_text": (results_by_q[i][0][0][:120] if results_by_q[i][0] else None)}
            for i in range(len(EVAL_CASES))
        ],
        "dedup_check": {"query": "30 days return window", "result_count": len(chunk_ids), "unique_chunk_ids": len(set(chunk_ids))},
    }
    out_path = tmp_path / "retrieval_eval_results.json"
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print("EVAL_METRICS", json.dumps(metrics))
    # reasonable thresholds for this controlled fixture with fake embeddings (measured)
    assert metrics["Recall@K"] >= 0.8
    assert metrics["MRR"] >= 0.6
    db_session.rollback()
