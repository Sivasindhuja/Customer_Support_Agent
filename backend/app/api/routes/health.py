from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Query

from app.core.config import get_settings
from app.schemas.auth import HealthResponse
from app.services.observability.metrics import metrics
from app.api.deps import require_roles
from app.models.entities import User

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    settings = get_settings()
    return HealthResponse(status="ok", environment=settings.app_env, time=datetime.now(timezone.utc))


@router.get("/metrics")
def get_metrics() -> dict:
    return metrics.snapshot()


@router.get("/admin/observability/metrics", dependencies=[Depends(require_roles("admin"))])
def get_admin_metrics(current_user: User = Depends(require_roles("admin"))) -> dict:
    return metrics.snapshot()


@router.get("/admin/observability/traces", dependencies=[Depends(require_roles("admin"))])
def get_traces(limit: int = Query(default=100, ge=1, le=500), current_user: User = Depends(require_roles("admin"))) -> dict:
    return {"items": metrics.traces(limit=limit), "count": len(metrics.traces(limit=limit))}
