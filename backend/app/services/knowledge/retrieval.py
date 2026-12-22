from __future__ import annotations

import json
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.entities import KnowledgeChunk, KnowledgeDocument
from app.services.knowledge import repository
from app.services.knowledge.bm25_index import BM25Index
from app.services.knowledge.embeddings import EmbeddingProvider
from app.services.knowledge.hybrid import RetrievedChunk, rrf_fuse
from app.services.knowledge.index_manager import IndexManager
from app.services.knowledge.vector_index import ChromaVectorIndex
from app.services.knowledge.weaviate_index import WeaviateVectorIndex


class RetrievalService:
    def __init__(
        self,
        embedding_provider: Optional[EmbeddingProvider] = None,
        vector_index=None,
        bm25_index: Optional[BM25Index] = None,
        index_manager: Optional[IndexManager] = None,
    ):
        self.settings = get_settings()
        self.embedding_provider = embedding_provider or EmbeddingProvider.get_instance()
        if vector_index is not None:
            self.vector_index = vector_index
        elif self.settings.vector_backend.lower() == "weaviate":
            self.vector_index = WeaviateVectorIndex()
        else:
            self.vector_index = ChromaVectorIndex()
        self.bm25_index = bm25_index or BM25Index()
        self.index_manager = index_manager or IndexManager(self.vector_index, self.bm25_index, self.embedding_provider)

    def search(self, db: Session, query: str, top_k: Optional[int] = None, approved_only: bool = True) -> List[RetrievedChunk]:
        q = (query or "").strip()
        if not q:
            return []
        k = top_k or self.settings.retrieval_top_k
        self.index_manager.ensure_ready(db)
        self.bm25_index.load()

        # approved filter
        allowed_ids = None
        where = None
        if approved_only:
            approved_chunks = repository.get_approved_chunks(db)
            allowed_ids = {c.id for c in approved_chunks}
            if not allowed_ids:
                return []
            # chroma where filter: is_approved true
            where = {"is_approved": True}

        sem_hits = []
        vector_enabled = (not self.settings.disable_vector_search) and (self.settings.vector_backend.lower() != "none")
        if vector_enabled:
            try:
                # semantic
                qvec = self.embedding_provider.embed_query(q)
                sem_hits = self.vector_index.query(qvec, top_k=self.settings.semantic_top_k, where=where)
                if approved_only and allowed_ids is not None:
                    sem_hits = [h for h in sem_hits if h.chunk_id in allowed_ids]
            except Exception:
                # fail-soft: keep BM25 results if vector backend/embeddings are misconfigured
                sem_hits = []

        # bm25
        bm_hits = self.bm25_index.query(q, top_k=self.settings.bm25_top_k, allowed_chunk_ids=allowed_ids)

        fused = rrf_fuse(sem_hits, bm_hits, top_k=k, rrf_k=self.settings.rrf_k)
        if not fused:
            return []
        chunk_ids = [cid for cid, _, _ in fused]
        chunks = repository.get_chunks_by_ids(db, chunk_ids)
        by_id = {c.id: c for c in chunks}

        results: List[RetrievedChunk] = []
        for cid, score, comp in fused:
            c = by_id.get(cid)
            if not c:
                continue
            doc = db.get(KnowledgeDocument, c.document_id)
            # enforce approved/active for customer-facing retrieval
            if approved_only:
                if not doc or not doc.is_approved or doc.status != "approved":
                    continue
            if doc and doc.status == "deleted":
                continue
            meta = {}
            try:
                if c.metadata_json:
                    meta = json.loads(c.metadata_json)
            except Exception:
                meta = {}
            results.append(
                RetrievedChunk(
                    chunk_id=c.id,
                    score=float(score),
                    document_id=c.document_id,
                    chunk_index=c.chunk_index,
                    title=doc.title if doc else None,
                    source_type=doc.source_type if doc else None,
                    text=c.text,
                    metadata=meta,
                    sources=comp,
                )
            )
        return results
