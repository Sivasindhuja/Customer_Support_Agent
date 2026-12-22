from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

import json
from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.entities import AuditEvent, User
from app.schemas.memory import MemoryItem, MemoryListResponse
from app.services.chat import conversation_service
from app.services.memory.repository import MemoryRepository
from app.services.memory.types import MemoryStatus

router = APIRouter(prefix="/memory", tags=["memory"])


@router.get("/me", response_model=MemoryListResponse, dependencies=[Depends(require_roles("customer"))])
def list_my_memories(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    customer = conversation_service.get_customer_for_user(db, current_user)
    if not customer:
        raise HTTPException(status_code=403, detail="No customer profile")
    repo = MemoryRepository(db)
    rows = repo.list_active_for_retrieval(customer.id, limit=100)
    # also include inactive/expired? spec says eligible memories inspect; return active/non-deleted for now
    items = [MemoryItem(id=r.id, memory_type=r.memory_type, memory_key=r.memory_key, content=r.content, status=r.status, source_type=r.source_type, created_at=r.created_at, updated_at=r.updated_at) for r in rows]
    return MemoryListResponse(items=items)


@router.delete("/me/{memory_id}", dependencies=[Depends(require_roles("customer"))])
def delete_my_memory(memory_id: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    customer = conversation_service.get_customer_for_user(db, current_user)
    if not customer:
        raise HTTPException(status_code=403, detail="No customer profile")
    repo = MemoryRepository(db)
    rec = repo.get_by_id_for_customer(memory_id, customer.id, include_deleted=False)
    if not rec:
        raise HTTPException(status_code=404, detail="Memory not found")
    repo.mark_deleted(memory_id, customer.id)
    db.add(AuditEvent(actor_user_id=current_user.id, actor_role=current_user.role, action="memory.delete", resource_type="customer_memory", resource_id=memory_id, outcome="success", details_json=json.dumps({"customer_id": customer.id})))
    db.commit()
    return {"status": "deleted", "id": memory_id}
