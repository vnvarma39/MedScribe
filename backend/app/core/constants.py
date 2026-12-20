"""
MedScribe — Clinical Domain Constants & Enums (re-exported from medscribe_core)
"""
from app.core.medscribe_core.constants import (
    ADMIN_ROUTES as _ADMIN_ROUTES,
    DISCLAIMER_TEXT,
    MAX_FIELD_LENGTHS,
    MAX_NOTE_LENGTH,
    NOTE_SOURCES as _NOTE_SOURCES,
    PRIORITY_LEVELS as _PRIORITY_LEVELS,
    SEVERITY_LEVELS as _SEVERITY_LEVELS,
)

SEVERITY_LEVELS = list(_SEVERITY_LEVELS)
PRIORITY_LEVELS = list(_PRIORITY_LEVELS)
NOTE_SOURCES = list(_NOTE_SOURCES)
ADMIN_ROUTES = list(_ADMIN_ROUTES)

__all__ = [
    "ADMIN_ROUTES",
    "DISCLAIMER_TEXT",
    "MAX_FIELD_LENGTHS",
    "MAX_NOTE_LENGTH",
    "NOTE_SOURCES",
    "PRIORITY_LEVELS",
    "SEVERITY_LEVELS",
]
