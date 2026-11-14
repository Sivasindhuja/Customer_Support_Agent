from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional


@dataclass
class RetrievedChunk:
    chunk_id: str
    score: float
    document_id: Optional[str]
    chunk_index: Optional[int]
    title: Optional[str]
    source_type: Optional[str]
    text: str
    metadata: Dict[str, Any]
    sources: Dict[str, float]  # component scores/ranks info


def rrf_fuse(
    semantic_hits: List[Any],
    bm25_hits: List[Any],
    top_k: int,
    rrf_k: int = 60,
) -> List[tuple[str, float, Dict[str, float]]]:
    """Return list of (chunk_id, fused_score, component_info) sorted desc."""
    scores: Dict[str, float] = {}
    info: Dict[str, Dict[str, float]] = {}

    for rank, h in enumerate(semantic_hits, start=1):
        cid = h.chunk_id
        scores[cid] = scores.get(cid, 0.0) + 1.0 / (rrf_k + rank)
        info.setdefault(cid, {})["semantic_rank"] = float(rank)
        info[cid]["semantic_score"] = float(getattr(h, "score", 0.0))

    for rank, h in enumerate(bm25_hits, start=1):
        cid = h.chunk_id
        scores[cid] = scores.get(cid, 0.0) + 1.0 / (rrf_k + rank)
        info.setdefault(cid, {})["bm25_rank"] = float(rank)
        info[cid]["bm25_score"] = float(getattr(h, "score", 0.0))

    ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    out = []
    for cid, score in ranked[:top_k]:
        out.append((cid, score, info.get(cid, {})))
    return out
