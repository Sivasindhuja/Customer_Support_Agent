import os
import subprocess
import sys
from pathlib import Path


def test_alembic_config_and_script_exist():
    root = Path(__file__).resolve().parents[2]  # backend/tests -> backend -> root
    assert (root / "backend" / "alembic.ini").exists()
    assert (root / "backend" / "alembic" / "env.py").exists()
    versions = list((root / "backend" / "alembic" / "versions").glob("*.py"))
    assert versions, "Expected at least one migration version"


def test_database_url_backend_practical():
    """Integration backend selection hook: tests run against configured DATABASE_URL.
    Default is SQLite in tests; can be set to PostgreSQL URL to run same suite against Postgres."""
    url = os.environ.get("DATABASE_URL", "")
    assert url.startswith("sqlite") or url.startswith("postgresql"), f"Unexpected DATABASE_URL scheme: {url}"
