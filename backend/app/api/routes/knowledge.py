import json
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.entities import User
from app.schemas.knowledge import (
    IngestionStatusOut,
    KnowledgeDocumentList,
    KnowledgeDocumentOut,
    MessageOut,
    RetrievalResponse,
    RetrievedChunkOut,
)
from app.services.knowledge.ingestion import IngestionService
from app.services.knowledge.retrieval import RetrievalService
from app.services.knowledge import repository

router = APIRouter(prefix="/admin/knowledge", tags=["knowledge"], dependencies=[Depends(require_roles("admin"))])


def _to_doc_out(doc) -> KnowledgeDocumentOut:
    return KnowledgeDocumentOut.model_validate(doc)


@router.post("/documents", response_model=IngestionStatusOut)
async def upload_document(
    title: Optional[str] = Form(default=None),
    approve: bool = Form(default=True),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    content = await file.read()
    svc = IngestionService()
    try:
        result = svc.ingest_document(db, title=title, filename=file.filename or "document", content=content, content_type=file.content_type, approve=approve)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    stats = None
    try:
        stats = json.loads(result.job.stats_json) if result.job.stats_json else None
    except Exception:
        stats = None
    return IngestionStatusOut(
        document_id=result.document.id,
        document_status=result.document.status,
        job_id=result.job.id,
        job_status=result.job.status,
        stage=result.job.stage,
        error_message=result.job.error_message,
        stats=stats,
    )


@router.get("/documents", response_model=KnowledgeDocumentList)
def list_documents(db: Session = Depends(get_db)):
    docs = repository.list_documents(db, include_deleted=True)
    return KnowledgeDocumentList(items=[_to_doc_out(d) for d in docs])


@router.get("/documents/{document_id}", response_model=IngestionStatusOut)
def get_document_status(document_id: str, db: Session = Depends(get_db)):
    doc = repository.get_document(db, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    job = repository.latest_job_for_document(db, document_id)
    stats = None
    if job and job.stats_json:
        try:
            stats = json.loads(job.stats_json)
        except Exception:
            stats = None
    return IngestionStatusOut(
        document_id=doc.id,
        document_status=doc.status,
        job_id=job.id if job else None,
        job_status=job.status if job else None,
        stage=job.stage if job else None,
        error_message=job.error_message if job else None,
        stats=stats,
    )


@router.post("/documents/{document_id}/reingest", response_model=IngestionStatusOut)
def reingest_document(document_id: str, approve: Optional[bool] = Query(default=None), db: Session = Depends(get_db)):
    svc = IngestionService()
    try:
        result = svc.reingest_document(db, document_id, approve=approve)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    stats = None
    try:
        stats = json.loads(result.job.stats_json) if result.job.stats_json else None
    except Exception:
        stats = None
    return IngestionStatusOut(
        document_id=result.document.id,
        document_status=result.document.status,
        job_id=result.job.id,
        job_status=result.job.status,
        stage=result.job.stage,
        error_message=result.job.error_message,
        stats=stats,
    )


@router.post("/documents/{document_id}/approve", response_model=KnowledgeDocumentOut)
def approve_document(document_id: str, approved: bool = Query(default=True), db: Session = Depends(get_db)):
    svc = IngestionService()
    doc = svc.approve_document(db, document_id, approved=approved)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    return _to_doc_out(doc)


@router.delete("/documents/{document_id}", response_model=MessageOut)
def delete_document(document_id: str, db: Session = Depends(get_db)):
    svc = IngestionService()
    ok = svc.delete_document(db, document_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Document not found")
    return MessageOut(detail="Document deleted and indexes rebuilt")


@router.post("/rebuild-indexes", response_model=MessageOut)
def rebuild_indexes(db: Session = Depends(get_db)):
    svc = IngestionService()
    result = svc.rebuild_indexes(db)
    return MessageOut(detail=f"Indexes rebuilt (generation={result.generation}, chunks={result.chunk_count}, status={result.status})")


@router.get("/search", response_model=RetrievalResponse)
def search_knowledge(
    q: str = Query(..., min_length=1),
    top_k: int = Query(default=5, ge=1, le=20),
    approved_only: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    svc = RetrievalService()
    results = svc.search(db, q, top_k=top_k, approved_only=approved_only)
    out = [
        RetrievedChunkOut(
            chunk_id=r.chunk_id,
            score=r.score,
            document_id=r.document_id,
            chunk_index=r.chunk_index,
            title=r.title,
            source_type=r.source_type,
            text=r.text,
            metadata=r.metadata,
            sources=r.sources,
        )
        for r in results
    ]
    return RetrievalResponse(query=q, results=out, total=len(out))
