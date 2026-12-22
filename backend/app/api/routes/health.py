from datetime import datetime, timezone
from fastapi import APIRouter

from app.core.config import get_settings
from app.schemas.auth import HealthResponse
from app.services.observability.metrics import metrics

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    settings = get_settings()
    return HealthResponse(status="ok", environment=settings.app_env, time=datetime.now(timezone.utc))


@router.get("/metrics")
def get_metrics() -> dict:
    return metrics.snapshot()
