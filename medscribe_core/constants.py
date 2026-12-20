"""
MedScribe Core — Canonical Clinical Domain Constants & Safety Bounds.
"""
from __future__ import annotations

SEVERITY_LEVELS: tuple[str, ...] = (
    "mild",
    "moderate",
    "severe",
    "life-threatening",
    "unknown",
)

PRIORITY_LEVELS: tuple[str, ...] = (
    "high",
    "medium",
    "low",
    "routine",
)

NOTE_SOURCES: tuple[str, ...] = (
    "Clinic",
    "ER",
    "ICU",
    "Inpatient",
    "Discharge",
    "Telehealth",
    "Urgent Care",
    "Other",
)

ADMIN_ROUTES: tuple[str, ...] = (
    "oral",
    "IV",
    "IM",
    "subcutaneous",
    "topical",
    "inhaled",
    "SL",
    "other",
)

# Max lengths aligned with SQLAlchemy ORM column constraints in backend/app/db/models.py
MAX_FIELD_LENGTHS: dict[str, int] = {
    "diagnosis_code": 20,
    "diagnosis_description": 500,
    "medication_name": 200,
    "medication_dosage": 100,
    "medication_frequency": 100,
    "medication_route": 100,
    "allergen": 200,
    "allergy_reaction": 300,
    "follow_up_task": 500,
    "follow_up_due_date": 100,
    "source_span": 300,
}

MAX_NOTE_LENGTH: int = 50_000
MAX_NOTE_BYTES: int = 50_000

DISCLAIMER_TEXT: str = (
    "Informational extraction only. Not medical advice, diagnosis, or treatment. "
    "Always verify against the original clinical chart and consult a qualified clinician."
)
