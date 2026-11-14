from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class KnowledgeDocumentOut(BaseModel):
    id: str
    title: str
    source_type: str
    original_filename: Optional[str] = None
    version: int
    status: str
    is_approved: bool
    content_hash: Optional[str] = None
    index_generation: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class KnowledgeDocumentList(BaseModel):
    items: List[KnowledgeDocumentOut]


class IngestionStatusOut(BaseModel):
    document_id: str
    document_status: str
    job_id: Optional[str] = None
    job_status: Optional[str] = None
    stage: Optional[str] = None
    error_message: Optional[str] = None
    stats: Optional[Dict[str, Any]] = None


class RetrievedChunkOut(BaseModel):
    chunk_id: str
    score: float
    document_id: Optional[str] = None
    chunk_index: Optional[int] = None
    title: Optional[str] = None
    source_type: Optional[str] = None
    text: str
    metadata: Dict[str, Any] = Field(default_factory=dict)
    sources: Dict[str, float] = Field(default_factory=dict)


class RetrievalResponse(BaseModel):
    query: str
    results: List[RetrievedChunkOut]
    total: int


class MessageOut(BaseModel):
    detail: str
