"""
MedScribe Core — Zero-Dependency Clinical NLP, De-identification & Validation.

Pure Python standard-library module shared across:
    - FastAPI backend (synced into backend/app/core/medscribe_core/)
    - Agent Skill package (synced into skills/medscribe-clinical-extractor/scripts/)
"""
from .constants import (
    ADMIN_ROUTES,
    DISCLAIMER_TEXT,
    MAX_FIELD_LENGTHS,
    MAX_NOTE_LENGTH,
    NOTE_SOURCES,
    PRIORITY_LEVELS,
    SEVERITY_LEVELS,
)
from .fallback import fallback_extract_entities, fallback_generate_summary
from .prompt import (
    EXTRACTION_SYSTEM_PROMPT,
    SUMMARY_SYSTEM_PROMPT,
    build_extraction_messages,
    build_summary_messages,
    sanitize_clinical_text,
)
from .redact import deidentify_text, redact_sensitive_log_text
from .validate import parse_json_response, validate_entities

__all__ = [
    "ADMIN_ROUTES",
    "DISCLAIMER_TEXT",
    "EXTRACTION_SYSTEM_PROMPT",
    "MAX_FIELD_LENGTHS",
    "MAX_NOTE_LENGTH",
    "NOTE_SOURCES",
    "PRIORITY_LEVELS",
    "SEVERITY_LEVELS",
    "SUMMARY_SYSTEM_PROMPT",
    "build_extraction_messages",
    "build_summary_messages",
    "deidentify_text",
    "fallback_extract_entities",
    "fallback_generate_summary",
    "parse_json_response",
    "redact_sensitive_log_text",
    "sanitize_clinical_text",
    "validate_entities",
]
