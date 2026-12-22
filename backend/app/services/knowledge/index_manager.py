from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.entities import KnowledgeChunk, KnowledgeDocument
from app.services.knowledge import repository
from app.services.knowledge.bm25_index import BM25Index
from app.services.knowledge.embedding_codec import decode_embedding, embedding_config_hash
from app.services.knowledge.embeddings import EmbeddingProvider
from app.services.knowledge.vector_index import ChromaVectorIndex
from app.services.knowledge.weaviate_index import WeaviateVectorIndex

logger = logging.getLogger(__name__)


@dataclass
class IndexBuildResult:
    generation: int
    chunk_count: int
    document_count: int
    status: str
    details: Dict[str, Any]


class IndexManager:
    def __init__(self, vector_index=None, bm25_index: Optional[BM25Index] = None, embedding_provider: Optional[EmbeddingProvider] = None):
        self.settings = get_settings()
        if vector_index is not None:
            self.vector_index = vector_index
        elif self.settings.vector_backend.lower() == "weaviate":
            self.vector_index = WeaviateVectorIndex()
        else:
            self.vector_index = ChromaVectorIndex()
        self.bm25_index = bm25_index or BM25Index()
        self.embedding_provider = embedding_provider or EmbeddingProvider.get_instance()

    def current_config_hash(self) -> str:
        # use configured embedding model/dims placeholder; actual dim may be known after load
        dim = 384
        try:
            if self.embedding_provider.is_loaded:
                dim = self.embedding_provider.info().dimension
        except Exception:
            pass
        return embedding_config_hash(self.settings.embedding_model, dim, self.settings.chunk_size, self.settings.chunk_overlap)

    def rebuild_all_from_db(self, db: Session) -> IndexBuildResult:
        """Idempotent rebuild: reset indexes and rebuild from non-deleted embedded chunks in DB.
        Visibility (approved-only) is enforced at retrieval time; this allows admin preview/search
        while guaranteeing deleted/superseded chunks are excluded.
        """
        repository.upsert_index_state(db, "hybrid", 0, "rebuilding", self.current_config_hash(), {"reason": "rebuild_started"})
        repository.upsert_index_state(db, "chroma", 0, "rebuilding", self.current_config_hash(), None)
        repository.upsert_index_state(db, "bm25", 0, "rebuilding", self.current_config_hash(), None)

        chunks = repository.get_indexable_chunks(db)
        docs = {c.document_id for c in chunks}
        embedded_chunks: List[KnowledgeChunk] = []
        bm25_chunks: List[KnowledgeChunk] = []
        for c in chunks:
            if c.embedding_blob and c.embedding_dim and c.embedding_model:
                embedded_chunks.append(c)
            # BM25 can index any chunk with text
            if c.text and c.text.strip():
                bm25_chunks.append(c)

        # Rebuild Chroma
        vector_enabled = (not self.settings.disable_vector_search) and (self.settings.vector_backend.lower() != "none")
        if not vector_enabled:
            chroma_status = "disabled"
        else:
            try:
                self.vector_index.reset()
                ids, embeddings, texts, metas = [], [], [], []
                for c in embedded_chunks:
                    try:
                        vec = decode_embedding(c.embedding_blob, c.embedding_dim)
                    except Exception:
                        continue
                    meta = self._chunk_metadata(db, c)
                    ids.append(c.id)
                    embeddings.append(vec)
                    texts.append(c.text)
                    metas.append(meta)
                if ids:
                    self.vector_index.upsert_chunks(ids, embeddings, texts, metas)
                chroma_status = "ok"
            except Exception as e:
                logger.exception("vector_rebuild_failed")
                chroma_status = "error"
                repository.upsert_index_state(db, "chroma", 0, "error", self.current_config_hash(), {"error": str(e)})

        # Rebuild BM25
        try:
            bm_ids, bm_texts, bm_metas = [], [], []
            for c in bm25_chunks:
                bm_ids.append(c.id)
                bm_texts.append(c.text)
                bm_metas.append(self._chunk_metadata(db, c))
            self.bm25_index.build(bm_ids, bm_texts, bm_metas)
            bm25_status = "ok"
        except Exception as e:
            logger.exception("bm25_rebuild_failed")
            bm25_status = "error"
            repository.upsert_index_state(db, "bm25", 0, "error", self.current_config_hash(), {"error": str(e)})

        # Determine generation
        prev = repository.get_index_state(db, "hybrid")
        generation = (prev.generation if prev else 0) + 1
        if bm25_status == "ok":
            overall = "ok" if chroma_status in {"ok", "disabled"} else "degraded"
        else:
            overall = "stale"
        details = {"chroma": chroma_status, "bm25": bm25_status, "chunk_count": len(bm25_chunks), "embedded_chunk_count": len(embedded_chunks), "document_count": len(docs)}
        repository.upsert_index_state(db, "chroma", generation, chroma_status, self.current_config_hash(), {"chunk_count": len(embedded_chunks)})
        repository.upsert_index_state(db, "bm25", generation, bm25_status, self.current_config_hash(), {"chunk_count": len(bm25_chunks)})
        repository.upsert_index_state(db, "hybrid", generation, overall, self.current_config_hash(), details)
        return IndexBuildResult(generation=generation, chunk_count=len(bm25_chunks), document_count=len(docs), status=overall, details=details)

    def ensure_ready(self, db: Session) -> None:
        state = repository.get_index_state(db, "hybrid")
        if state is None or state.status in {"stale", "rebuilding", "error"}:
            self.rebuild_all_from_db(db)
            return
        # if indexes empty but DB has indexable chunks, rebuild
        bm25_loaded = self.bm25_index.load()
        if not bm25_loaded:
            if repository.get_indexable_chunks(db):
                self.rebuild_all_from_db(db)
                return
        # try load bm25 from disk
        self.bm25_index.load()

    def mark_stale(self, db: Session, reason: str) -> None:
        cur = repository.get_index_state(db, "hybrid")
        gen = cur.generation if cur else 0
        details = {"reason": reason}
        repository.upsert_index_state(db, "hybrid", gen, "stale", self.current_config_hash(), details)
        repository.upsert_index_state(db, "chroma", gen, "stale", self.current_config_hash(), details)
        repository.upsert_index_state(db, "bm25", gen, "stale", self.current_config_hash(), details)

    def _chunk_metadata(self, db: Session, chunk: KnowledgeChunk) -> Dict[str, Any]:
        doc = db.get(KnowledgeDocument, chunk.document_id)
        meta = {
            "chunk_id": chunk.id,
            "document_id": chunk.document_id,
            "chunk_index": chunk.chunk_index,
            "title": doc.title if doc else None,
            "source_type": doc.source_type if doc else None,
            "status": doc.status if doc else None,
            "is_approved": bool(doc.is_approved) if doc else False,
        }
        # include selected chunk metadata
        try:
            if chunk.metadata_json:
                extra = json.loads(chunk.metadata_json)
                if isinstance(extra, dict):
                    for k in ("char_start", "char_end", "filename"):
                        if k in extra:
                            meta[k] = extra[k]
        except Exception:
            pass
        return meta
