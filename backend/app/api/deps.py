"""
MedScribe — FastAPI Route Dependencies
"""
from __future__ import annotations

from typing import Optional

from fastapi import Depends, Header, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import is_loopback_host, verify_api_key
from app.db.database import get_db


def get_pagination(
    page: int = Query(1, ge=1, description="Page number (1-indexed)"),
    per_page: int = Query(
        settings.DEFAULT_PAGE_SIZE,
        ge=1,
        le=settings.MAX_PAGE_SIZE,
        description="Items per page",
    ),
) -> dict:
    """Shared pagination dependency."""
    return {"page": page, "per_page": per_page, "offset": (page - 1) * per_page}


def require_api_key(
    authorization: Optional[str] = Header(None, alias="Authorization"),
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
) -> None:
    """
    Fail-closed API key auth:
      - If settings.API_KEY is configured, every /api/v1/* request must match it.
      - If settings.API_KEY is empty and BIND_HOST is non-loopback (or
        ALLOW_UNAUTH_LOCAL is False), fail closed with HTTP 503.
    """
    expected = (settings.API_KEY or "").strip()
    if not expected:
        if is_loopback_host(settings.BIND_HOST) and settings.ALLOW_UNAUTH_LOCAL:
            return
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="API authentication is required for non-loopback deployments. Configure API_KEY.",
        )

    token = ""
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    elif x_api_key:
        token = x_api_key.strip()

    if not verify_api_key(token, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key",
            headers={"WWW-Authenticate": "Bearer"},
        )


__all__ = ["get_db", "get_pagination", "require_api_key"]
