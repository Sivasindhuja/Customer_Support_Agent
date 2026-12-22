from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.entities import IngestionJob, KnowledgeChunk, KnowledgeDocument
from app.services.knowledge.chunking import chunk_text
from app.services.knowledge.embedding_codec import EMBEDDING_FORMAT, encode_embedding, embedding_config_hash
from app.services.knowledge.embeddings import EmbeddingProvider
from app.services.knowledge.extraction import ExtractionError, extract_text
from app.services.knowledge.index_manager import IndexManager

logger = logging.getLogger(__name__)


@dataclass
class IngestionResult:
    document: KnowledgeDocument
    job: IngestionJob
    chunk_count: int


def _utcnow():
    return datetime.now(timezone.utc)


class IngestionService:
    def __init__(self, embedding_provider: Optional[EmbeddingProvider] = None, index_manager: Optional[IndexManager] = None):
        self.settings = get_settings()
        self.embedding_provider = embedding_provider or EmbeddingProvider.get_instance()
        self.index_manager = index_manager or IndexManager(embedding_provider=self.embedding_provider)

    def validate_upload(self, filename: str, content_type: Optional[str], content: bytes) -> None:
        if not content:
            raise ExtractionError("Empty document")
        if len(content) > self.settings.max_upload_size_bytes:
            raise ExtractionError(f"File too large (max {self.settings.max_upload_size_bytes} bytes)")
        # type/extension checked in extractor
        extract_text(content[:0] or content, filename, content_type) if False else None
        # basic allowlist: rely on detect in extraction; enforce configured mime categories loosely
        ct = (content_type or "").lower().split(";")[0].strip()
        allowed = [a.lower() for a in self.settings.allowed_upload_types_list]
        name = (filename or "").lower()
        ext_ok = name.endswith((".txt", ".md", ".markdown", ".pdf"))
        mime_ok = (not ct) or ct in allowed or ct == "application/octet-stream" or ct.startswith("text/")
        if not ext_ok and not mime_ok:
            raise ExtractionError("Unsupported file type")

    def ingest_document(self, db: Session, *, title: Optional[str], filename: str, content: bytes, content_type: Optional[str], approve: bool = True) -> IngestionResult:
        """Create/update document from uploaded content, chunk, embed, persist, and rebuild indexes."""
        self.validate_upload(filename, content_type, content)
        extracted = extract_text(content, filename, content_type)
        doc_title = title.strip() if title and title.strip() else extracted.title
        content_hash = hashlib.sha256(content).hexdigest()
        status = "approved" if approve else "draft"

        # Upsert document by hash+filename? better: create new document each upload; for re-ingest use separate method.
        doc = KnowledgeDocument(
            title=doc_title,
            source_path=None,
            source_type=extracted.source_type,
            original_filename=filename,
            content_hash=content_hash,
            version=1,
            status=status,
            is_approved=bool(approve),
            original_content=content,
            extracted_text=extracted.text,
            metadata_json=json.dumps(extracted.metadata),
            index_generation=0,
        )
        db.add(doc)
        db.flush()
        job = IngestionJob(document_id=doc.id, stage="extract", status="running", started_at=_utcnow())
        db.add(job)
        db.commit()
        db.refresh(doc)
        db.refresh(job)

        try:
            return self._process_document(db, doc, job, extracted.text)
        except Exception as e:
            logger.exception("ingestion_failed", extra={"document_id": doc.id})
            job.status = "failed"
            job.stage = "error"
            job.error_message = str(e)[:2000]
            job.finished_at = _utcnow()
            doc.status = "failed"
            db.add(job)
            db.add(doc)
            db.commit()
            self.index_manager.mark_stale(db, reason=f"ingestion_failed:{doc.id}")
            raise

    def reingest_document(self, db: Session, document_id: str, *, approve: Optional[bool] = None) -> IngestionResult:
        doc = db.get(KnowledgeDocument, document_id)
        if not doc or doc.status == "deleted":
            raise ValueError("Document not found")
        if not doc.original_content and not doc.extracted_text:
            raise ValueError("No durable content available for re-ingestion")
        if approve is not None:
            doc.is_approved = bool(approve)
            doc.status = "approved" if approve else "draft"
        doc.version = int(doc.version or 1) + 1
        db.add(doc)
        job = IngestionJob(document_id=doc.id, stage="extract", status="running", started_at=_utcnow())
        db.add(job)
        db.commit()
        db.refresh(doc)
        db.refresh(job)

        text = doc.extracted_text
        if not text and doc.original_content:
            extracted = extract_text(doc.original_content, doc.original_filename or doc.title, None)
            text = extracted.text
            doc.extracted_text = text
            doc.metadata_json = json.dumps(extracted.metadata)
            db.add(doc)
            db.commit()

        try:
            return self._process_document(db, doc, job, text or "")
        except Exception as e:
            logger.exception("reingestion_failed", extra={"document_id": doc.id})
            job.status = "failed"
            job.stage = "error"
            job.error_message = str(e)[:2000]
            job.finished_at = _utcnow()
            doc.status = "failed"
            db.add(job)
            db.add(doc)
            db.commit()
            self.index_manager.mark_stale(db, reason=f"reingestion_failed:{doc.id}")
            raise

    def _process_document(self, db: Session, doc: KnowledgeDocument, job: IngestionJob, text: str) -> IngestionResult:
        # mark stale before mutating indexed state
        self.index_manager.mark_stale(db, reason=f"updating:{doc.id}")

        # replace chunks
        from app.services.knowledge.repository import delete_chunks_for_document
        delete_chunks_for_document(db, doc.id)
        db.commit()

        job.stage = "chunk"
        db.add(job); db.commit()
        chunks = chunk_text(text, chunk_size=self.settings.chunk_size, chunk_overlap=self.settings.chunk_overlap)
        if not chunks:
            raise ExtractionError("No chunks produced from document")

        job.stage = "embed"
        db.add(job); db.commit()
        vectors = None
        info = None
        cfg_hash = None
        vector_enabled = (not self.settings.disable_vector_search) and (self.settings.vector_backend.lower() != "none")
        if vector_enabled:
            texts = [c.text for c in chunks]
            vectors = self.embedding_provider.embed_texts(texts, batch_size=self.settings.embedding_batch_size)
            info = self.embedding_provider.info()
            cfg_hash = embedding_config_hash(info.model_name, info.dimension, self.settings.chunk_size, self.settings.chunk_overlap)

        for i, c in enumerate(chunks):
            meta = {"char_start": c.char_start, "char_end": c.char_end, "content_hash": c.content_hash}
            vec = vectors[i] if vectors is not None else None
            row = KnowledgeChunk(
                document_id=doc.id,
                chunk_index=c.index,
                text=c.text,
                char_start=c.char_start,
                char_end=c.char_end,
                metadata_json=json.dumps(meta),
                embedding_blob=encode_embedding(vec) if vec is not None else None,
                embedding_dim=len(vec) if vec is not None else None,
                embedding_model=info.model_name if info is not None else None,
                embedding_format=EMBEDDING_FORMAT if vec is not None else None,
                embedding_config_hash=cfg_hash,
                content_hash=c.content_hash,
            )
            db.add(row)
        db.commit()

        # rebuild indexes from durable approved DB state (idempotent, consistent)
        job.stage = "index"
        db.add(job); db.commit()
        try:
            build = self.index_manager.rebuild_all_from_db(db)
            doc.index_generation = build.generation
        except Exception as e:
            self.index_manager.mark_stale(db, reason=f"index_build_failed:{doc.id}")
            raise e

        job.status = "completed"
        job.stage = "done"
        job.finished_at = _utcnow()
        job.stats_json = json.dumps({"chunk_count": len(chunks), "embedding_model": (info.model_name if info else None), "embedding_dim": (info.dimension if info else None), "vector_search_disabled": self.settings.disable_vector_search, "vector_backend": self.settings.vector_backend})
        # keep approved status if set
        if doc.is_approved and doc.status != "deleted":
            doc.status = "approved"
        db.add(job)
        db.add(doc)
        db.commit()
        db.refresh(doc)
        db.refresh(job)
        return IngestionResult(document=doc, job=job, chunk_count=len(chunks))

    def delete_document(self, db: Session, document_id: str) -> bool:
        doc = db.get(KnowledgeDocument, document_id)
        if not doc:
            return False
        self.index_manager.mark_stale(db, reason=f"deleting:{doc.id}")
        # remove chunks and mark deleted (keep record for audit/versioning) - durable content can be retained minimally or cleared; clear heavy blobs
        from app.services.knowledge.repository import delete_chunks_for_document
        delete_chunks_for_document(db, doc.id)
        doc.status = "deleted"
        doc.is_approved = False
        doc.extracted_text = None
        doc.original_content = None
        db.add(doc)
        db.commit()
        # rebuild to guarantee no stale hits
        self.index_manager.rebuild_all_from_db(db)
        return True

    def approve_document(self, db: Session, document_id: str, approved: bool = True) -> Optional[KnowledgeDocument]:
        doc = db.get(KnowledgeDocument, document_id)
        if not doc or doc.status == "deleted":
            return None
        doc.is_approved = bool(approved)
        doc.status = "approved" if approved else "draft"
        db.add(doc)
        db.commit()
        db.refresh(doc)
        # visibility change requires index rebuild/filter consistency
        self.index_manager.rebuild_all_from_db(db)
        return doc

    def rebuild_indexes(self, db: Session):
        return self.index_manager.rebuild_all_from_db(db)
