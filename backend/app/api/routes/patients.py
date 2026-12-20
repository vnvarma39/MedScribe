"""
MedScribe — Patient API Routes

Endpoints:
    POST   /api/v1/patients/           Create a new patient
    GET    /api/v1/patients/           List patients (paginated + search)
    GET    /api/v1/patients/{id}       Get single patient
    PATCH  /api/v1/patients/{id}       Update patient
    DELETE /api/v1/patients/{id}       Delete patient
    GET    /api/v1/patients/{id}/notes Patient note history
"""
from __future__ import annotations

from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_pagination
from app.api.routes.notes import _get_latest_extraction_statuses
from app.db.models import ClinicalNote, Patient
from app.schemas.note import NoteResponse, PaginatedNotesResponse
from app.schemas.patient import (
    PatientCreate,
    PatientListResponse,
    PatientResponse,
    PatientUpdate,
)

router = APIRouter(prefix="/patients", tags=["Patients"])


def _build_patient_response(patient: Patient, db: Session) -> PatientResponse:
    note_count = (
        db.query(func.count(ClinicalNote.id))
        .filter(ClinicalNote.patient_id == patient.id)
        .scalar()
        or 0
    )
    data = PatientResponse.model_validate(patient)
    data.note_count = note_count
    return data


def _get_note_counts(patient_ids: List[int], db: Session) -> Dict[int, int]:
    """Batch-fetch note counts for multiple patients (avoids N+1)."""
    if not patient_ids:
        return {}
    rows = (
        db.query(ClinicalNote.patient_id, func.count(ClinicalNote.id))
        .filter(ClinicalNote.patient_id.in_(patient_ids))
        .group_by(ClinicalNote.patient_id)
        .all()
    )
    return {patient_id: count for patient_id, count in rows}


# ── POST /patients/ ───────────────────────────────────────────────────────────
@router.post(
    "/",
    response_model=PatientResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new patient",
)
def create_patient(
    patient_in: PatientCreate,
    db: Session = Depends(get_db),
) -> PatientResponse:
    if patient_in.mrn:
        existing = db.query(Patient).filter(Patient.mrn == patient_in.mrn).first()
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Patient with MRN '{patient_in.mrn}' already exists (id={existing.id})",
            )

    patient = Patient(**patient_in.model_dump())
    db.add(patient)
    db.commit()
    db.refresh(patient)
    return _build_patient_response(patient, db)


# ── GET /patients/ ────────────────────────────────────────────────────────────
@router.get(
    "/",
    response_model=PatientListResponse,
    summary="List patients with pagination and search",
)
def list_patients(
    search: Optional[str] = Query(None, max_length=200, description="Full-text search on patient name or MRN"),
    pagination: dict = Depends(get_pagination),
    db: Session = Depends(get_db),
) -> PatientListResponse:
    query = db.query(Patient)

    if search:
        term = f"%{search}%"
        query = query.filter((Patient.name.ilike(term)) | (Patient.mrn.ilike(term)))

    total = query.count()
    patients = (
        query.order_by(Patient.created_at.desc())
        .offset(pagination["offset"])
        .limit(pagination["per_page"])
        .all()
    )

    counts = _get_note_counts([p.id for p in patients], db)
    items = []
    for p in patients:
        data = PatientResponse.model_validate(p)
        data.note_count = counts.get(p.id, 0)
        items.append(data)

    return PatientListResponse(
        total=total,
        page=pagination["page"],
        per_page=pagination["per_page"],
        items=items,
    )


# ── GET /patients/{id} ────────────────────────────────────────────────────────
@router.get(
    "/{patient_id}",
    response_model=PatientResponse,
    summary="Get a single patient by ID",
)
def get_patient(patient_id: int, db: Session = Depends(get_db)) -> PatientResponse:
    patient = db.query(Patient).filter(Patient.id == patient_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail=f"Patient {patient_id} not found")
    return _build_patient_response(patient, db)


# ── PATCH /patients/{id} ──────────────────────────────────────────────────────
@router.patch(
    "/{patient_id}",
    response_model=PatientResponse,
    summary="Update patient fields",
)
def update_patient(
    patient_id: int,
    patient_in: PatientUpdate,
    db: Session = Depends(get_db),
) -> PatientResponse:
    patient = db.query(Patient).filter(Patient.id == patient_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail=f"Patient {patient_id} not found")

    update_data = patient_in.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(patient, field, value)

    db.commit()
    db.refresh(patient)
    return _build_patient_response(patient, db)


# ── DELETE /patients/{id} ─────────────────────────────────────────────────────
@router.delete(
    "/{patient_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a patient and all associated notes",
)
def delete_patient(patient_id: int, db: Session = Depends(get_db)) -> None:
    patient = db.query(Patient).filter(Patient.id == patient_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail=f"Patient {patient_id} not found")
    db.delete(patient)
    db.commit()


# ── GET /patients/{id}/notes ──────────────────────────────────────────────────
@router.get(
    "/{patient_id}/notes",
    response_model=PaginatedNotesResponse,
    summary="Get all clinical notes for a patient",
)
def get_patient_notes(
    patient_id: int,
    pagination: dict = Depends(get_pagination),
    db: Session = Depends(get_db),
) -> PaginatedNotesResponse:
    patient = db.query(Patient).filter(Patient.id == patient_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail=f"Patient {patient_id} not found")

    query = db.query(ClinicalNote).filter(ClinicalNote.patient_id == patient_id)
    total = query.count()
    notes = (
        query.order_by(ClinicalNote.created_at.desc())
        .offset(pagination["offset"])
        .limit(pagination["per_page"])
        .all()
    )

    statuses = _get_latest_extraction_statuses([n.id for n in notes], db)
    items = []
    for note in notes:
        note_resp = NoteResponse.model_validate(note)
        note_resp.extraction_status = statuses.get(note.id)
        items.append(note_resp)

    return PaginatedNotesResponse(
        total=total,
        page=pagination["page"],
        per_page=pagination["per_page"],
        items=items,
    )
