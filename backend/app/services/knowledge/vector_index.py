from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.core.config import get_settings


@dataclass
class VectorHit:
    chunk_id: str
    score: float
    metadata: Dict[str, Any]


class ChromaVectorIndex:
    def __init__(self, persist_dir: Optional[str] = None, collection_name: str = "knowledge_chunks"):
        settings = get_settings()
        self.persist_dir = str(Path(persist_dir or settings.chroma_persist_dir))
        self.collection_name = collection_name
        self._client = None
        self._collection = None

    def _ensure_client(self):
        if self._client is not None:
            return
        import chromadb  # lazy import

        Path(self.persist_dir).mkdir(parents=True, exist_ok=True)
        self._client = chromadb.PersistentClient(path=self.persist_dir)
        self._collection = self._client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    @property
    def collection(self):
        self._ensure_client()
        return self._collection

    def is_available(self) -> bool:
        try:
            _ = self.collection
            return True
        except Exception:
            return False

    def reset(self) -> None:
        self._ensure_client()
        try:
            self._client.delete_collection(self.collection_name)
        except Exception:
            pass
        self._collection = self._client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def upsert_chunks(self, ids: List[str], embeddings: List[List[float]], documents: List[str], metadatas: List[Dict[str, Any]]) -> None:
        if not ids:
            return
        self.collection.upsert(ids=ids, embeddings=embeddings, documents=documents, metadatas=metadatas)

    def delete_by_document_id(self, document_id: str) -> None:
        try:
            self.collection.delete(where={"document_id": document_id})
        except Exception:
            # fallback: try getting ids (not always supported efficiently) - ignore if empty
            pass

    def delete_ids(self, ids: List[str]) -> None:
        if not ids:
            return
        try:
            self.collection.delete(ids=ids)
        except Exception:
            pass

    def query(self, query_embedding: List[float], top_k: int, where: Optional[Dict[str, Any]] = None) -> List[VectorHit]:
        if top_k <= 0:
            return []
        try:
            res = self.collection.query(
                query_embeddings=[query_embedding],
                n_results=top_k,
                where=where,
                include=["metadatas", "distances"],
            )
        except Exception:
            return []
        ids = (res.get("ids") or [[]])[0]
        metas = (res.get("metadatas") or [[]])[0]
        dists = (res.get("distances") or [[]])[0]
        hits: List[VectorHit] = []
        for cid, meta, dist in zip(ids, metas, dists):
            # cosine distance in chroma: smaller is better; convert to similarity-like score
            try:
                score = 1.0 - float(dist)
            except Exception:
                score = 0.0
            hits.append(VectorHit(chunk_id=str(cid), score=score, metadata=meta or {}))
        return hits

    def count(self) -> int:
        try:
            return int(self.collection.count())
        except Exception:
            return 0
