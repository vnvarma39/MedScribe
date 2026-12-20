"""
MedScribe — Request Security, Auth, SSRF Guard, Rate Limit & Header Middleware.
"""
from __future__ import annotations

import hmac
import ipaddress
import threading
import time
import uuid
from collections import defaultdict, deque
from typing import Deque
from urllib.parse import urlparse

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.medscribe_core.constants import MAX_NOTE_LENGTH
from app.core.medscribe_core.prompt import sanitize_clinical_text

_ALLOWED_OLLAMA_HOSTNAMES = frozenset({"localhost", "127.0.0.1", "::1", "ollama", "host.docker.internal"})
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def sanitize_input(text: str, max_length: int = MAX_NOTE_LENGTH) -> str:
    """Normalize Unicode, strip null/ANSI/control bytes, and clamp note length."""
    return sanitize_clinical_text(text, max_length=max_length)


def is_loopback_host(host: str) -> bool:
    """Return True when bind host is strictly local loopback."""
    return (host or "").strip().lower() in _LOOPBACK_HOSTS


def verify_api_key(provided_key: str, expected_key: str) -> bool:
    """Constant-time API key comparison."""
    if not provided_key or not expected_key:
        return False
    return hmac.compare_digest(provided_key.encode("utf-8"), expected_key.encode("utf-8"))


def validate_llm_base_url(url: str) -> str:
    """
    Validate LLM/Ollama base URL against scheme smuggling and cloud-metadata SSRF.
    Allows HTTPS public APIs and explicit local Ollama hostnames over HTTP(S).
    """
    if not url or not isinstance(url, str):
        raise ValueError("LLM base URL must be a non-empty string.")
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(f"Unsupported URL scheme: {parsed.scheme!r}")
    hostname = (parsed.hostname or "").lower()
    if not hostname:
        raise ValueError("LLM base URL is missing a hostname.")

    # Block link-local / cloud metadata addresses explicitly.
    try:
        ip = ipaddress.ip_address(hostname)
        if ip.is_link_local or ip.is_multicast or ip.is_unspecified:
            raise ValueError(f"Blocked disallowed IP address: {hostname}")
        if ip.is_private and not ip.is_loopback:
            raise ValueError(f"Blocked private network IP address: {hostname}")
    except ValueError as exc:
        if "Blocked " in str(exc):
            raise
        # Hostname (not literal IP)
        if parsed.scheme == "http" and hostname not in _ALLOWED_OLLAMA_HOSTNAMES:
            raise ValueError("Plain HTTP LLM base URL is only allowed for local Ollama hosts.")

    return url.strip()


class InMemoryRateLimiter:
    """Simple sliding-window per-client rate limiter for single-worker deployments."""

    def __init__(self, max_requests: int = 120, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, client_key: str) -> bool:
        if self.max_requests <= 0:
            return True
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._hits[client_key]
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                return False
            bucket.append(now)
            return True


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach baseline HTTP security headers and request correlation ID."""

    def __init__(self, app, rate_limiter: InMemoryRateLimiter | None = None) -> None:
        super().__init__(app)
        self._rate_limiter = rate_limiter

    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
        request.state.request_id = request_id

        if self._rate_limiter and request.url.path.startswith("/api/"):
            client_ip = request.client.host if request.client else "unknown"
            if not self._rate_limiter.allow(client_ip):
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Rate limit exceeded", "request_id": request_id},
                    headers={"X-Request-ID": request_id},
                )

        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response
