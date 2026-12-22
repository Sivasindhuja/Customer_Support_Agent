import logging
import time
import uuid
from collections import defaultdict, deque

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.api.routes.auth import router as auth_router
from app.api.routes.chat import router as chat_router
from app.api.routes.health import router as health_router
from app.api.routes.knowledge import router as knowledge_router
from app.api.routes.support import router as support_router
from app.api.routes.memory import router as memory_router
from app.core.config import get_settings
from app.core.logging import setup_logging
from app.db.session import SessionLocal
from app.services.auth_service import get_session_by_id
from app.services.observability.metrics import metrics
from app.core.request_context import set_request_id

logger = logging.getLogger(__name__)


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        request.state.request_id = request_id
        set_request_id(request_id)
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            duration_ms = (time.perf_counter() - start) * 1000
            metrics.record_request(path=request.url.path, method=request.method, status_code=500, latency_ms=duration_ms)
            logger.exception(
                "unhandled_exception",
                extra={"request_id": request_id, "path": request.url.path, "method": request.method},
            )
            return JSONResponse(status_code=500, content={"detail": "Internal server error", "request_id": request_id})
        duration_ms = (time.perf_counter() - start) * 1000
        metrics.record_request(path=request.url.path, method=request.method, status_code=response.status_code, latency_ms=duration_ms)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Process-Time-Ms"] = str(int(duration_ms))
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

    def reset(self):
        self.events.clear()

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


class CSRFMiddleware(BaseHTTPMiddleware):
    """Consistent CSRF enforcement for unsafe cookie-authenticated requests.

    - Applies to state-changing methods when a session cookie is present.
    - Requires a valid X-CSRF-Token matching the active DB-backed session.
    - If no session cookie is present, does not block (allows future non-cookie auth).
    - Unauthenticated/invalid cookie sessions are rejected for unsafe requests.
    - Auth entry points (e.g. login) are exempt to allow establishing a session.
    """

    EXEMPT_PATHS = {"/auth/login", "/auth/register"}

    async def dispatch(self, request: Request, call_next):
        if request.method in {"GET", "HEAD", "OPTIONS"}:
            return await call_next(request)
        if request.url.path in self.EXEMPT_PATHS:
            return await call_next(request)

        settings = get_settings()
        session_id = request.cookies.get(settings.session_cookie_name)
        if not session_id:
            # No cookie-auth context; do not interfere with potential future auth schemes.
            return await call_next(request)

        csrf_header = request.headers.get("X-CSRF-Token")
        db = SessionLocal()
        try:
            sess = get_session_by_id(db, session_id)
            if not sess:
                return JSONResponse(status_code=401, content={"detail": "Invalid or expired session"})
            if not csrf_header or csrf_header != sess.csrf_token:
                return JSONResponse(status_code=403, content={"detail": "CSRF validation failed"})
        finally:
            db.close()

        return await call_next(request)


settings = get_settings()
setup_logging(settings.log_level)

app = FastAPI(title=settings.app_name)

app.add_middleware(RequestContextMiddleware)
app.add_middleware(SimpleRateLimitMiddleware)
app.add_middleware(CSRFMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Expose for test isolation/reset (in-memory limiter state)
app.state._rate_limit_events = None  # set lazily via middleware lookup helper if needed


app.include_router(health_router)
app.include_router(auth_router)
app.include_router(knowledge_router)
app.include_router(chat_router)
app.include_router(support_router)
app.include_router(memory_router)
