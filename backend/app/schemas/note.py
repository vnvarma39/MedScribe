"""
MedScribe — Clinical Note Pydantic Schemas
"""
from __future__ import annotations

from datetime import date, datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.medscribe_core.constants import DISCLAIMER_TEXT, MAX_NOTE_LENGTH
from app.core.security import sanitize_input
from app.schemas.entities import (
    AllergyResponse,
    DiagnosisResponse,
    ExtractionJobResponse,
    FollowUpResponse,
    MedicationResponse,
)


class NoteBase(BaseModel):
    patient_id: int = Field(..., description="ID of the patient this note belongs to")
    raw_text: str = Field(
        ...,
        min_length=10,
        max_length=MAX_NOTE_LENGTH,
        description="Unstructured clinical note text",
    )
    note_date: Optional[date] = Field(None, description="Date of the clinical note")
    source: Optional[str] = Field(
        None,
        max_length=100,
        description="Origin of the note (e.g. ER, Clinic, ICU, Discharge)",
    )
    provider: Optional[str] = Field(None, max_length=200, description="Attending provider name")


class NoteCreate(NoteBase):
    """Request schema for ingesting a new clinical note."""

    @field_validator("raw_text", mode="before")
    @classmethod
    def sanitize_raw_text(cls, value: object) -> object:
        if isinstance(value, str):
            # Preserve overflow so Pydantic raises 422 rather than silently truncating.
            if len(value) > MAX_NOTE_LENGTH:
                return sanitize_input(value, max_length=len(value))
            return sanitize_input(value, max_length=MAX_NOTE_LENGTH)
        return value


class NoteResponse(NoteBase):
    """Basic note response (list view)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    extraction_status: Optional[str] = None  # Derived from latest ExtractionJob


class NoteDetailResponse(NoteResponse):
    """Full note response with all extracted entities."""

    diagnoses: List[DiagnosisResponse] = []
    medications: List[MedicationResponse] = []
    allergies: List[AllergyResponse] = []
    follow_ups: List[FollowUpResponse] = []
    extraction_jobs: List[ExtractionJobResponse] = []
    disclaimer: str = DISCLAIMER_TEXT


class PaginatedNotesResponse(BaseModel):
    """Response schema for paginated note list."""

    total: int
    page: int
    per_page: int
    items: List[NoteResponse]


class SummaryResponse(BaseModel):
    """AI-generated clinical summary."""

    note_id: int
    summary: str
    model_used: str
    generated_at: datetime
    disclaimer: str = DISCLAIMER_TEXT
