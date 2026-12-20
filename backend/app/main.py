"""
MedScribe — FastAPI Application Entry Point
"""
from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.deps import require_api_key
from app.core.config import settings
from app.core.logging import logger, setup_logging
from app.core.security import InMemoryRateLimiter, SecurityHeadersMiddleware
from app.db.database import create_tables


# ── Lifespan (startup / shutdown) ─────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    setup_logging(debug=settings.DEBUG)
    logger.info("Starting {} v{}", settings.APP_NAME, settings.APP_VERSION)
    create_tables()
    logger.info("Database tables verified / created")
    yield
    logger.info("Shutting down {}", settings.APP_NAME)


# ── Application ───────────────────────────────────────────────────────────────
app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description=settings.APP_DESCRIPTION,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

# ── Security Headers & Rate Limit ─────────────────────────────────────────────
rate_limiter = InMemoryRateLimiter(max_requests=settings.RATE_LIMIT_PER_MINUTE, window_seconds=60)
app.add_middleware(SecurityHeadersMiddleware, rate_limiter=rate_limiter)

# ── CORS (never combine wildcard origin with credentials) ─────────────────────
has_wildcard_origin = "*" in settings.CORS_ORIGINS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=not has_wildcard_origin,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-API-Key", "X-Request-ID"],
)


# ── Global Exception Handler (redacted; never leaks internal exceptions) ──────
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None) or uuid.uuid4().hex[:16]
    logger.error(
        "Unhandled exception request_id={} method={} path={} type={}",
        request_id,
        request.method,
        request.url.path,
        type(exc).__name__,
    )
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error", "request_id": request_id},
        headers={"X-Request-ID": request_id},
    )


# ── Health Check (public) ─────────────────────────────────────────────────────
@app.get("/health", tags=["System"], summary="Health check")
def health_check() -> dict:
    return {
        "status": "healthy",
        "app": settings.APP_NAME,
        "version": settings.APP_VERSION,
    }


@app.get("/", tags=["System"], summary="API root")
def root() -> dict:
    return {
        "message": f"Welcome to {settings.APP_NAME}",
        "version": settings.APP_VERSION,
        "docs": "/docs",
        "redoc": "/redoc",
    }


# ── Register Routers (auth-guarded) ───────────────────────────────────────────
from app.api.routes import notes, patients, stats  # noqa: E402

API_PREFIX = "/api/v1"
AUTH_DEP = [Depends(require_api_key)]

app.include_router(notes.router, prefix=API_PREFIX, dependencies=AUTH_DEP)
app.include_router(patients.router, prefix=API_PREFIX, dependencies=AUTH_DEP)
app.include_router(stats.router, prefix=API_PREFIX, dependencies=AUTH_DEP)
