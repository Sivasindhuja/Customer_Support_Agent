import os
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# Configure test DB before importing app modules that read settings
_tmpdir = tempfile.mkdtemp()
_test_db_path = Path(_tmpdir) / "test.db"
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_test_db_path.as_posix()}")
os.environ.setdefault("SESSION_SECRET", "test-secret")
os.environ.setdefault("SESSION_COOKIE_SECURE", "false")
os.environ.setdefault("APP_ENV", "test")

from app.core.config import get_settings  # noqa: E402

get_settings.cache_clear()

from app.api.deps import get_db  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.seed import seed_mock_data  # noqa: E402
from app.main import app  # noqa: E402
from app.models import entities  # noqa: F401,E402


@pytest.fixture(scope="session")
def db_engine():
    settings = get_settings()
    connect_args = {"check_same_thread": False} if settings.is_sqlite else {}
    kwargs = {}
    if settings.database_url.startswith("sqlite:///:memory:"):
        kwargs["poolclass"] = StaticPool
    engine = create_engine(settings.database_url, connect_args=connect_args, **kwargs)
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture()
def db_session(db_engine):
    TestingSessionLocal = sessionmaker(bind=db_engine, autocommit=False, autoflush=False, expire_on_commit=False)
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.rollback()
        db.close()


@pytest.fixture(scope="session", autouse=True)
def seed_data(db_engine):
    TestingSessionLocal = sessionmaker(bind=db_engine, autocommit=False, autoflush=False, expire_on_commit=False)
    db = TestingSessionLocal()
    try:
        from app.db.seed import seed_mock_data_db
        seed_mock_data_db(db)
    finally:
        db.close()


@pytest.fixture()
def client(db_engine):
    TestingSessionLocal = sessionmaker(bind=db_engine, autocommit=False, autoflush=False, expire_on_commit=False)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def _reset_rate_limiter_state():
    # Best-effort reset of in-memory login/mutation rate limiter between tests.
    try:
        from app.main import SimpleRateLimitMiddleware, app as _app
        stack = getattr(_app, "middleware_stack", None)
        seen = set()
        while stack is not None and id(stack) not in seen:
            seen.add(id(stack))
            if isinstance(stack, SimpleRateLimitMiddleware) and hasattr(stack, "reset"):
                stack.reset()
            stack = getattr(stack, "app", None)
    except Exception:
        pass
    yield
    try:
        from app.main import SimpleRateLimitMiddleware, app as _app
        stack = getattr(_app, "middleware_stack", None)
        seen = set()
        while stack is not None and id(stack) not in seen:
            seen.add(id(stack))
            if isinstance(stack, SimpleRateLimitMiddleware) and hasattr(stack, "reset"):
                stack.reset()
            stack = getattr(stack, "app", None)
    except Exception:
        pass

