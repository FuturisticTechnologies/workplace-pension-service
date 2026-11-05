"""Pytest fixtures."""
from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path
from tempfile import gettempdir
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

_TEST_DB = Path(gettempdir()) / f"payroll-futuristic-test-{uuid4().hex}.db"
_TEST_DB_URI = _TEST_DB.as_posix()

# CI and the Docker verification target provide an explicit PostgreSQL test URL.
# Native development keeps the isolated SQLite fallback for fast local runs.
_test_database_url = os.getenv("TEST_DATABASE_URL") or os.getenv("DATABASE_URL")
_test_database_url_sync = os.getenv("TEST_DATABASE_URL_SYNC") or os.getenv(
    "DATABASE_URL_SYNC"
)
if not _test_database_url and os.getenv("APP_CONFIG_FILE"):
    from app.core.config import Settings

    configured_settings = Settings()
    _test_database_url = configured_settings.database_url
    _test_database_url_sync = configured_settings.database_url_sync
if os.getenv("TEST_REQUIRE_POSTGRES", "false").lower() == "true" and not (
    _test_database_url or ""
).startswith("postgresql"):
    raise RuntimeError("TEST_REQUIRE_POSTGRES=true requires a PostgreSQL test database")

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault(
    "APP_SECRET_KEY",
    "test-secret-key-that-is-long-enough-for-validation",
)
if os.getenv("TEST_DATABASE_URL"):
    os.environ["DATABASE_URL"] = _test_database_url or ""
    os.environ["DATABASE_URL_SYNC"] = _test_database_url_sync or ""
else:
    os.environ.setdefault(
        "DATABASE_URL",
        _test_database_url or f"sqlite+aiosqlite:///{_TEST_DB_URI}",
    )
    os.environ.setdefault(
        "DATABASE_URL_SYNC",
        _test_database_url_sync or f"sqlite:///{_TEST_DB_URI}",
    )
os.environ.setdefault("APP_CORS_ORIGINS", "http://localhost:4200,http://127.0.0.1:4200")


@pytest.fixture(scope="session")
def client() -> Iterator[TestClient]:
    from app.main import app

    with TestClient(app) as c:
        yield c

    _TEST_DB.unlink(missing_ok=True)


@pytest.fixture
def auth_headers(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": "admin@payrollfuturistic.co.uk",
            "password": "Admin12345!",
        },
    )
    assert response.status_code == 200
    body = response.json()
    return {
        "Authorization": f"Bearer {body['access_token']}",
        "X-Tenant-ID": body["tenant_id"],
    }
