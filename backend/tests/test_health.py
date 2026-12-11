"""Tests for the FastAPI health endpoint, database ping handling, and CORS."""

import os
from pathlib import Path
import sys
from unittest.mock import patch

from dotenv import load_dotenv
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

load_dotenv(BACKEND_DIR.parent / ".env")

# Provide fallback test values only when env/.env is absent (e.g., CI).
os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+psycopg://smartmess:test_only@localhost:5440/smartmess360",
)
os.environ.setdefault("JWT_SECRET", "test-only-jwt-secret")
os.environ.setdefault("BARCODE_PEPPER", "test-only-barcode-pepper")
os.environ.setdefault("FRONTEND_URL", "http://localhost:5500")

from app.main import app  # noqa: E402

client = TestClient(app)


def test_health_check_returns_ok_when_database_is_connected() -> None:
    """GET /api/v1/health returns HTTP 200 and connected payload against Postgres."""
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "database": "connected",
        "version": "1.0.0",
    }


def test_health_check_returns_503_when_database_is_unreachable() -> None:
    """GET /api/v1/health returns HTTP 503 when database ping fails."""
    with patch("app.main.ping_database", return_value=False):
        response = client.get("/api/v1/health")

    assert response.status_code == 503
    assert response.json() == {
        "status": "error",
        "database": "disconnected",
        "version": "1.0.0",
    }


def test_cors_allows_configured_frontend_origins() -> None:
    """CORS middleware allows http://localhost:5500 and http://127.0.0.1:5500."""
    for origin in ("http://localhost:5500", "http://127.0.0.1:5500"):
        response = client.get("/api/v1/health", headers={"Origin": origin})
        assert response.headers.get("access-control-allow-origin") == origin


def test_swagger_docs_endpoint_loads() -> None:
    """GET /docs returns HTTP 200 with Swagger UI HTML."""
    response = client.get("/docs")
    assert response.status_code == 200
    assert "Swagger UI" in response.text
