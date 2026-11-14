"""Utilities for initializing the database (dev convenience).

Migrations (Alembic) are the preferred path for schema evolution.
This helper ensures tables exist for local/dev bootstrapping and tests.
"""
from app.db.base import Base
from app.db.session import engine
from app.models import entities  # noqa: F401  ensure models imported


def init_db() -> None:
    Base.metadata.create_all(bind=engine)
