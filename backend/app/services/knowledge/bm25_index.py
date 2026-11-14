from __future__ import annotations

import json
import math
import pickle
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from rank_bm25 import BM25Okapi

from app.core.config import get_settings


TOKEN_RE = re.compile(r"[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*")


def tokenize(text: str) -> List[str]:
    # Simple deterministic tokenizer preserving SKU-like tokens and alphanumerics
    return [t.lower() for t in TOKEN_RE.findall(text or "")]


@dataclass
class BM25Hit:
    chunk_id: str
    score: float
    metadata: Dict[str, Any]


class BM25Index:
    def __init__(self, index_path: Optional[str] = None):
        settings = get_settings()
        self.index_path = Path(index_path or settings.bm25_index_path)
        self._bm25: Optional[BM25Okapi] = None
        self._chunk_ids: List[str] = []
        self._metadatas: List[Dict[str, Any]] = []
        self._corpus_tokens: List[List[str]] = []

    @property
    def is_built(self) -> bool:
        return self._bm25 is not None and len(self._chunk_ids) > 0

    def build(self, chunk_ids: List[str], texts: List[str], metadatas: List[Dict[str, Any]]) -> None:
        self._chunk_ids = list(chunk_ids)
        self._metadatas = list(metadatas)
        self._corpus_tokens = [tokenize(t) for t in texts]
        if self._corpus_tokens:
            self._bm25 = BM25Okapi(self._corpus_tokens)
        else:
            self._bm25 = None
        self.save()

    def save(self) -> None:
        self.index_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "chunk_ids": self._chunk_ids,
            "metadatas": self._metadatas,
            "corpus_tokens": self._corpus_tokens,
        }
        with self.index_path.open("wb") as f:
            pickle.dump(payload, f)

    def load(self) -> bool:
        if not self.index_path.exists():
            return False
        try:
            with self.index_path.open("rb") as f:
                payload = pickle.load(f)
            self._chunk_ids = payload.get("chunk_ids", [])
            self._metadatas = payload.get("metadatas", [])
            self._corpus_tokens = payload.get("corpus_tokens", [])
            self._bm25 = BM25Okapi(self._corpus_tokens) if self._corpus_tokens else None
            return True
        except Exception:
            self._bm25 = None
            self._chunk_ids = []
            self._metadatas = []
            self._corpus_tokens = []
            return False

    def clear(self) -> None:
        self._bm25 = None
        self._chunk_ids = []
        self._metadatas = []
        self._corpus_tokens = []
        try:
            if self.index_path.exists():
                self.index_path.unlink()
        except Exception:
            pass

    def query(self, query: str, top_k: int, allowed_chunk_ids: Optional[set] = None) -> List[BM25Hit]:
        if not self._bm25 or top_k <= 0:
            return []
        tokens = tokenize(query)
        if not tokens:
            return []
        scores = self._bm25.get_scores(tokens)
        qset = set(tokens)
        ranked = []
        for i, s in enumerate(scores):
            cid = self._chunk_ids[i]
            if allowed_chunk_ids is not None and cid not in allowed_chunk_ids:
                continue
            doc_tokens = self._corpus_tokens[i] if i < len(self._corpus_tokens) else []
            overlap = sum(1 for t in qset if t in doc_tokens)
            ranked.append((i, float(s), overlap))
        # sort by BM25 score desc, then lexical overlap desc for exact/keyword matches
        ranked.sort(key=lambda x: (x[1], x[2]), reverse=True)
        hits: List[BM25Hit] = []
        for i, s, overlap in ranked:
            if s <= 0 and overlap <= 0:
                continue
            cid = self._chunk_ids[i]
            # keep BM25 score but ensure positive signal when lexical match exists
            eff = s if s > 0 else float(overlap) * 0.1
            hits.append(BM25Hit(chunk_id=cid, score=eff, metadata=self._metadatas[i] or {}))
            if len(hits) >= top_k:
                break
        return hits
