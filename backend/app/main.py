import logging
import time
import uuid
from collections import defaultdict, deque

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.api.routes.auth import router as auth_router
from app.api.routes.health import router as health_router
from app.api.routes.knowledge import router as knowledge_router
from app.core.config import get_settings
from app.core.logging import setup_logging

logger = logging.getLogger(__name__)


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        request.state.request_id = request_id
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            logger.exception(
                "unhandled_exception",
                extra={"request_id": request_id, "path": request.url.path, "method": request.method},
            )
            return JSONResponse(status_code=500, content={"detail": "Internal server error", "request_id": request_id})
        duration_ms = int((time.perf_counter() - start) * 1000)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Process-Time-Ms"] = str(duration_ms)
        logger.info(
            "request_completed",
            extra={
                "request_id": request_id,
                "path": request.url.path,
                "method": request.method,
                "status_code": response.status_code,
            },
        )
        return response


class SimpleRateLimitMiddleware(BaseHTTPMiddleware):
    """Lightweight in-memory rate-limit hook (best-effort, single-process only)."""

    def __init__(self, app, default_limit: int = 120, login_limit: int = 10, window_seconds: int = 60):
        super().__init__(app)
        self.default_limit = default_limit
        self.login_limit = login_limit
        self.window = window_seconds
        self.events = defaultdict(deque)

    async def dispatch(self, request: Request, call_next):
        # Apply stricter limit to login; baseline hook for auth/mutating requests.
        if request.url.path.startswith("/auth") or request.method not in {"GET", "HEAD", "OPTIONS"}:
            now = time.time()
            client = request.client.host if request.client else "unknown"
            key = f"{client}:{request.url.path}:{request.method}"
            q = self.events[key]
            cutoff = now - self.window
            while q and q[0] < cutoff:
                q.popleft()
            limit = self.login_limit if request.url.path == "/auth/login" and request.method == "POST" else self.default_limit
            if len(q) >= limit:
                return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded"})
            q.append(now)
        return await call_next(request)


settings = get_settings()
setup_logging(settings.log_level)

app = FastAPI(title=settings.app_name)

app.add_middleware(RequestContextMiddleware)
app.add_middleware(SimpleRateLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(auth_router)
app.include_router(knowledge_router)
