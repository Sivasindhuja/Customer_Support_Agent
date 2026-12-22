from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class MemoryItem(BaseModel):
    id: str
    memory_type: str
    memory_key: str
    content: str
    status: str
    source_type: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class MemoryListResponse(BaseModel):
    items: list[MemoryItem] = Field(default_factory=list)
