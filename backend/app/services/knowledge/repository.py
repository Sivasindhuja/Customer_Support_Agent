from __future__ import annotations

import json
from typing import Iterable, List, Optional, Sequence

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.entities import IndexState, IngestionJob, KnowledgeChunk, KnowledgeDocument


def get_document(db: Session, document_id: str) -> Optional[KnowledgeDocument]:
    return db.get(KnowledgeDocument, document_id)


def list_documents(db: Session, include_deleted: bool = True) -> List[KnowledgeDocument]:
    stmt = select(KnowledgeDocument).order_by(KnowledgeDocument.created_at.desc())
    if not include_deleted:
        stmt = stmt.where(KnowledgeDocument.status != "deleted")
    return list(db.execute(stmt).scalars().all())


def get_chunks_for_document(db: Session, document_id: str) -> List[KnowledgeChunk]:
    stmt = select(KnowledgeChunk).where(KnowledgeChunk.document_id == document_id).order_by(KnowledgeChunk.chunk_index)
    return list(db.execute(stmt).scalars().all())


def get_chunks_by_ids(db: Session, chunk_ids: Sequence[str]) -> List[KnowledgeChunk]:
    if not chunk_ids:
        return []
    stmt = select(KnowledgeChunk).where(KnowledgeChunk.id.in_(list(chunk_ids)))
    rows = list(db.execute(stmt).scalars().all())
    by_id = {c.id: c for c in rows}
    return [by_id[cid] for cid in chunk_ids if cid in by_id]


def get_approved_chunks(db: Session) -> List[KnowledgeChunk]:
    stmt = (
        select(KnowledgeChunk)
        .join(KnowledgeDocument, KnowledgeChunk.document_id == KnowledgeDocument.id)
        .where(KnowledgeDocument.status == "approved", KnowledgeDocument.is_approved == True)  # noqa: E712
        .order_by(KnowledgeDocument.id, KnowledgeChunk.chunk_index)
    )
    return list(db.execute(stmt).scalars().all())


def get_indexable_chunks(db: Session) -> List[KnowledgeChunk]:
    """All non-deleted chunks for index builds (visibility filtered at query time)."""
    stmt = (
        select(KnowledgeChunk)
        .join(KnowledgeDocument, KnowledgeChunk.document_id == KnowledgeDocument.id)
        .where(KnowledgeDocument.status != "deleted")
        .order_by(KnowledgeDocument.id, KnowledgeChunk.chunk_index)
    )
    return list(db.execute(stmt).scalars().all())


def delete_chunks_for_document(db: Session, document_id: str) -> None:
    db.execute(delete(KnowledgeChunk).where(KnowledgeChunk.document_id == document_id))


def upsert_index_state(db: Session, component: str, generation: int, status: str, config_hash: Optional[str] = None, details: Optional[dict] = None) -> IndexState:
    stmt = select(IndexState).where(IndexState.component == component)
    row = db.execute(stmt).scalar_one_or_none()
    if row is None:
        row = IndexState(component=component, generation=generation, status=status, config_hash=config_hash, details_json=json.dumps(details) if details else None)
        db.add(row)
    else:
        row.generation = generation
        row.status = status
        row.config_hash = config_hash
        row.details_json = json.dumps(details) if details else None
        db.add(row)
    db.commit()
    db.refresh(row)
    return row


def get_index_state(db: Session, component: str) -> Optional[IndexState]:
    stmt = select(IndexState).where(IndexState.component == component)
    return db.execute(stmt).scalar_one_or_none()


def latest_job_for_document(db: Session, document_id: str) -> Optional[IngestionJob]:
    stmt = (
        select(IngestionJob)
        .where(IngestionJob.document_id == document_id)
        .order_by(IngestionJob.created_at.desc())
    )
    return db.execute(stmt).scalars().first()
