"""Shared pytest fixtures using an isolated temporary SQLite database per test."""

import os
from pathlib import Path
import secrets
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Set ephemeral test secret before importing app config (never hardcoded)
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("JWT_SECRET_KEY", secrets.token_urlsafe(48))
os.environ.setdefault("MCP_TOKEN_PEPPER", secrets.token_urlsafe(48))

from app.core.config import get_settings  # noqa: E402
from app.db.base import Base  # noqa: E402
import app.models  # noqa: F401, E402
from app.db.session import build_engine, get_db, reset_engine  # noqa: E402
from app.main import create_app  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402


@pytest.fixture()
def db_session(tmp_path: Path):
    """Provide a fresh schema-initialized database session per test."""
    db_file = tmp_path / "test_twiggy.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    engine = build_engine(db_url)
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def client(db_session: Session):
    """FastAPI TestClient wired to the isolated per-test DB session."""
    get_settings.cache_clear()
    reset_engine()
    app = create_app()
    app.state.mcp_session_factory = sessionmaker(
        bind=db_session.get_bind(),
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )

    def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
