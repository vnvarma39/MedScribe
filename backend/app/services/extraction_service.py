"""
MedScribe — Extraction Orchestration Service

Coordinates the full pipeline:
    ClinicalNote  ->  LLM extraction (de-identified)  ->  Validated entities  ->  DB persistence
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core.logging import logger
from app.core.medscribe_core.redact import redact_sensitive_log_text
from app.db.database import SessionLocal
from app.db.models import (
    Allergy,
    ClinicalNote,
    Diagnosis,
    ExtractionJob,
    FollowUp,
    Medication,
)
from app.services.llm_service import llm_service


def run_extraction(note: ClinicalNote, db: Session) -> ExtractionJob:
    """Run entity extraction for a note and persist validated entities to DB."""
    provider_name, _, _, model_name = llm_service.get_provider_and_model()
    job = ExtractionJob(
        note_id=note.id,
        status="running",
        llm_provider=provider_name,
        model_used=model_name,
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    logger.info("Starting extraction job={} for note={}", job.id, note.id)

    try:
        entities, duration_ms, provider_used, model_used = llm_service.extract_entities(
            note.raw_text
        )

        job.llm_provider = provider_used
        job.model_used = model_used

        for d in entities.get("diagnoses", []):
            db.add(
                Diagnosis(
                    note_id=note.id,
                    code=d.get("code") or None,
                    description=d["description"],
                    severity=d.get("severity") or "unknown",
                )
            )

        for m in entities.get("medications", []):
            db.add(
                Medication(
                    note_id=note.id,
                    name=m["name"],
                    dosage=m.get("dosage") or None,
                    frequency=m.get("frequency") or None,
                    route=m.get("route") or None,
                )
            )

        for a in entities.get("allergies", []):
            db.add(
                Allergy(
                    note_id=note.id,
                    allergen=a["allergen"],
                    reaction=a.get("reaction") or None,
                    severity=a.get("severity") or "unknown",
                )
            )

        for f in entities.get("follow_ups", []):
            db.add(
                FollowUp(
                    note_id=note.id,
                    task=f["task"],
                    due_date=f.get("due_date") or None,
                    priority=f.get("priority") or "routine",
                )
            )

        job.status = "completed"
        job.duration_ms = duration_ms
        job.completed_at = datetime.now(timezone.utc)
        db.commit()

        logger.info(
            "Extraction job={} completed in {} ms [{}:{}] — diagnoses={}, meds={}, allergies={}, followups={}",
            job.id,
            duration_ms,
            provider_used,
            model_used,
            len(entities.get("diagnoses", [])),
            len(entities.get("medications", [])),
            len(entities.get("allergies", [])),
            len(entities.get("follow_ups", [])),
        )

    except Exception as exc:
        job.status = "failed"
        safe_msg = redact_sensitive_log_text(f"{type(exc).__name__}: {str(exc)[:200]}")
        job.error_message = safe_msg
        job.completed_at = datetime.now(timezone.utc)
        db.commit()
        logger.error("Extraction job={} failed: {}", job.id, safe_msg)
        raise

    return job


def run_extraction_background(note_id: int) -> None:
    """Background-safe wrapper creating its own DB session."""
    db = SessionLocal()
    try:
        note = db.query(ClinicalNote).filter(ClinicalNote.id == note_id).first()
        if not note:
            logger.error("Background extraction: note_id={} not found", note_id)
            return
        run_extraction(note, db)
    except Exception as exc:
        logger.error(
            "Background extraction failed for note_id={}: {}", note_id, type(exc).__name__
        )
    finally:
        db.close()
