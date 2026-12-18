"""Tests for health endpoints and structured error handling."""

from datetime import datetime
from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import get_settings  # noqa: E402
from app.main import app, create_app  # noqa: E402


@pytest.fixture(autouse=True)
def clear_settings_cache():
    """Ensure settings cache is reset before and after each test."""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_health_returns_ok_status_and_iso_timestamp() -> None:
    with TestClient(app) as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "RepoGenius AI API"
    assert body["environment"] == "development"
    parsed_ts = datetime.fromisoformat(body["timestamp"])
    assert parsed_ts.tzinfo is not None


def test_health_config_returns_booleans_without_exposing_secrets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret_gemini = "AIzaSySecretTestValue12345"
    secret_supabase_key = "sb_secret_test_value_98765"
    secret_supabase_url = "https://example-project.supabase.co"

    monkeypatch.setenv("GEMINI_API_KEY", secret_gemini)
    monkeypatch.setenv("SUPABASE_URL", secret_supabase_url)
    monkeypatch.setenv("SUPABASE_ANON_KEY", secret_supabase_key)
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "")

    with TestClient(app) as client:
        response = client.get("/api/health/config")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["gemini_configured"] is True
    assert body["supabase_configured"] is True
    assert body["supabase_url_configured"] is True
    assert body["supabase_anon_key_configured"] is True
    assert body["supabase_service_role_configured"] is False
    assert secret_gemini not in response.text
    assert secret_supabase_key not in response.text
    assert secret_supabase_url not in response.text


def test_health_config_unconfigured_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "GEMINI_API_KEY",
        "SUPABASE_URL",
        "SUPABASE_ANON_KEY",
        "SUPABASE_SERVICE_ROLE_KEY",
    ):
        monkeypatch.setenv(key, "")

    with TestClient(app) as client:
        response = client.get("/api/health/config")

    assert response.status_code == 200
    body = response.json()
    assert body["gemini_configured"] is False
    assert body["supabase_configured"] is False


def test_404_returns_structured_error_without_stack_trace() -> None:
    with TestClient(app) as client:
        response = client.get("/api/does-not-exist")

    assert response.status_code == 404
    body = response.json()
    assert body["status"] == "error"
    assert body["error"]["code"] == "not_found"
    assert body["error"]["status_code"] == 404
    assert body["error"]["path"] == "/api/does-not-exist"
    assert "Traceback" not in response.text


def test_unhandled_exception_returns_500_without_leaking_trace() -> None:
    isolated_app = create_app()

    @isolated_app.get("/api/test-boom")
    def boom() -> None:
        raise RuntimeError("sensitive internal detail")

    with TestClient(isolated_app, raise_server_exceptions=False) as client:
        response = client.get("/api/test-boom")

    assert response.status_code == 500
    body = response.json()
    assert body["status"] == "error"
    assert body["error"]["code"] == "internal_server_error"
    assert body["error"]["status_code"] == 500
    assert "sensitive internal detail" not in response.text
    assert "Traceback" not in response.text
