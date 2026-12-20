"""
MedScribe Backend — Structured Logging via Loguru (with PHI/secret redaction)
"""
from __future__ import annotations

import sys

from loguru import logger

from app.core.medscribe_core.redact import redact_sensitive_log_text


def _redacting_patcher(record: dict) -> None:
    """Scrub API keys and common PHI identifiers before writing log sinks."""
    msg = record.get("message")
    if isinstance(msg, str) and msg:
        record["message"] = redact_sensitive_log_text(msg)


def setup_logging(debug: bool = False) -> None:
    """Configure loguru with redacted console + rotating file output."""
    logger.remove()
    logger.configure(patcher=_redacting_patcher)

    log_level = "DEBUG" if debug else "INFO"

    logger.add(
        sys.stdout,
        level=log_level,
        colorize=True,
        format=(
            "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
            "<level>{level: <8}</level> | "
            "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> | "
            "<level>{message}</level>"
        ),
    )

    logger.add(
        "logs/medscribe.log",
        level="DEBUG",
        rotation="10 MB",
        retention="14 days",
        compression="zip",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} | {message}",
        enqueue=True,
    )

    logger.info("Logging initialized — level={}", log_level)


__all__ = ["logger", "setup_logging"]
