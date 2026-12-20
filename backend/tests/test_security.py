"""
MedScribe — Backend Security Hardening Tests
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.security import (
    InMemoryRateLimiter,
    sanitize_input,
    validate_llm_base_url,
    verify_api_key,
)
from app.main import app


def test_security_headers_attached(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"
    assert resp.headers["Referrer-Policy"] == "no-referrer"
    assert resp.headers["Cache-Control"] == "no-store"
    assert "X-Request-ID" in resp.headers


def test_default_cors_has_no_wildcard():
    assert "*" not in settings.CORS_ORIGINS


def test_sanitize_input_strips_null_and_ansi():
    cleaned = sanitize_input("Note\x00\x1b[32m text\x1b[0m")
    assert "\x00" not in cleaned
    assert "\x1b" not in cleaned
    assert cleaned == "Note text"


def test_verify_api_key_constant_time():
    assert verify_api_key("secret-token", "secret-token") is True
    assert verify_api_key("wrong-token", "secret-token") is False
    assert verify_api_key("", "secret-token") is False
    assert verify_api_key("secret-token", "") is False


@pytest.mark.parametrize(
    "bad_url",
    [
        "file:///etc/passwd",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5:8000/v1",
        "http://evil.example.com/v1",
        "ftp://example.com/v1",
        "",
    ],
)
def test_validate_llm_base_url_blocks_ssrf(bad_url):
    with pytest.raises(ValueError):
        validate_llm_base_url(bad_url)


@pytest.mark.parametrize(
    "good_url",
    [
        "https://openrouter.ai/api/v1",
        "https://api.groq.com/openai/v1",
        "http://localhost:11434/v1",
        "http://127.0.0.1:11434/v1",
        "http://host.docker.internal:11434/v1",
    ],
)
def test_validate_llm_base_url_allows_safe_hosts(good_url):
    assert validate_llm_base_url(good_url) == good_url


def test_rate_limiter_blocks_over_limit():
    limiter = InMemoryRateLimiter(max_requests=2, window_seconds=60)
    assert limiter.allow("client-a") is True
    assert limiter.allow("client-a") is True
    assert limiter.allow("client-a") is False
    assert limiter.allow("client-b") is True


def test_api_key_auth_enforced_when_configured(client, monkeypatch):
    monkeypatch.setattr(settings, "API_KEY", "test-secret-key-123")
    # /health stays public
    assert client.get("/health").status_code == 200
    # /api/v1/* requires auth
    assert client.get("/api/v1/patients/").status_code == 401
    assert (
        client.get("/api/v1/patients/", headers={"Authorization": "Bearer wrong"}).status_code
        == 401
    )
    ok_resp = client.get(
        "/api/v1/patients/", headers={"Authorization": "Bearer test-secret-key-123"}
    )
    assert ok_resp.status_code == 200
    x_key_resp = client.get("/api/v1/patients/", headers={"X-API-Key": "test-secret-key-123"})
    assert x_key_resp.status_code == 200


def test_non_loopback_without_api_key_fails_closed(client, monkeypatch):
    monkeypatch.setattr(settings, "API_KEY", "")
    monkeypatch.setattr(settings, "BIND_HOST", "0.0.0.0")
    resp = client.get("/api/v1/patients/")
    assert resp.status_code == 503


def test_global_exception_handler_redacts_error_message():
    route_path = "/__test_boom_secret__"

    @app.get(route_path)
    def _boom():
        raise RuntimeError("SECRET_DB_PASSWORD_LEAK")

    try:
        with TestClient(app, raise_server_exceptions=False) as tc:
            resp = tc.get(route_path)
        assert resp.status_code == 500
        body = resp.json()
        assert body["detail"] == "Internal server error"
        assert "SECRET_DB_PASSWORD_LEAK" not in resp.text
        assert "request_id" in body
    finally:
        app.router.routes[:] = [r for r in app.router.routes if getattr(r, "path", "") != route_path]


def test_oversized_note_rejected_with_422(client):
    p = client.post("/api/v1/patients/", json={"name": "Cap Test"}).json()
    huge = "Clinical note body. " * 3000  # > 50,000 chars
    resp = client.post("/api/v1/notes/", json={"patient_id": p["id"], "raw_text": huge})
    assert resp.status_code == 422


def test_note_sanitizes_null_bytes_and_ansi(client):
    p = client.post("/api/v1/patients/", json={"name": "Sanitize Test"}).json()
    resp = client.post(
        "/api/v1/notes/",
        json={
            "patient_id": p["id"],
            "raw_text": "Patient has\x00 \x1b[31mHypertension\x1b[0m and takes Lisinopril.",
        },
    )
    assert resp.status_code == 201
    raw = resp.json()["raw_text"]
    assert "\x00" not in raw
    assert "\x1b" not in raw
    assert "Hypertension" in raw
