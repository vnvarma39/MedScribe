"""
MedScribe Core — Negation-Aware Deterministic Clinical Heuristic Extractor.

Pure stdlib fallback used when external LLM APIs are offline, rate-limited,
or running in air-gapped local mode.
"""
from __future__ import annotations

import re
from typing import Any

from .constants import DISCLAIMER_TEXT

KNOWN_DIAGNOSES: tuple[tuple[str, str, str], ...] = (
    ("Type 2 Diabetes Mellitus", "E11.9", "moderate"),
    ("Type 2 Diabetes", "E11.9", "moderate"),
    ("T2DM", "E11.9", "moderate"),
    ("Essential Hypertension", "I10", "moderate"),
    ("Hypertension", "I10", "moderate"),
    ("COPD exacerbation", "J44.1", "severe"),
    ("Chronic Obstructive Pulmonary Disease", "J44.9", "moderate"),
    ("COPD", "J44.9", "moderate"),
    ("Congestive Heart Failure", "I50.9", "severe"),
    ("CHF", "I50.9", "severe"),
    ("Coronary Artery Disease", "I25.10", "moderate"),
    ("Rheumatoid Arthritis", "M06.9", "moderate"),
    ("RA flare", "M06.9", "moderate"),
    ("STEMI", "I21.3", "severe"),
    ("Myocardial Infarction", "I21.9", "severe"),
    ("Community-acquired pneumonia", "J18.9", "moderate"),
    ("Pneumonia", "J18.9", "moderate"),
    ("Hypoglycemia", "E16.2", "severe"),
    ("Hyperlipidemia", "E78.5", "mild"),
    ("Asthma", "J45.9", "moderate"),
    ("Atrial Fibrillation", "I48.9", "moderate"),
    ("Chronic Kidney Disease", "N18.9", "moderate"),
    ("Osteoarthritis", "M19.9", "mild"),
    ("Depression", "F32.9", "mild"),
    ("Anxiety", "F41.9", "mild"),
    ("Septic arthritis", "M00.9", "severe"),
    ("Peripheral edema", "R60.0", "mild"),
    ("Chest pain", "R07.9", "moderate"),
)

KNOWN_DRUGS: tuple[str, ...] = (
    "Metformin",
    "Glipizide",
    "Lisinopril",
    "Amlodipine",
    "Atorvastatin",
    "Empagliflozin",
    "Tiotropium Bromide",
    "Tiotropium",
    "Albuterol/Ipratropium",
    "Albuterol",
    "Furosemide",
    "Methylprednisolone",
    "Prednisone",
    "Azithromycin",
    "Fluticasone/Salmeterol",
    "Spironolactone",
    "Carvedilol",
    "Methotrexate",
    "Folic acid",
    "Hydroxychloroquine",
    "Naproxen",
    "Celecoxib",
    "Aspirin",
    "Clopidogrel",
    "Metoprolol succinate",
    "Metoprolol",
    "Nitroglycerin",
    "Insulin glargine",
    "Insulin",
    "Dextrose",
    "Gabapentin",
    "Omeprazole",
    "Losartan",
    "Simvastatin",
    "Levothyroxine",
)

_NEGATION_RE = re.compile(
    r"\b(?:no|not|denies|denied|without|negative\s+for|no\s+history\s+of|"
    r"no\s+evidence\s+of|ruled\s+out|absent|free\s+of)\b",
    re.IGNORECASE,
)

_NON_ALLERGEN_PHRASES = frozenset(
    {
        "none",
        "none known",
        "none reported",
        "nkda",
        "nka",
        "no known allergies",
        "no known drug allergies",
        "no known food allergies",
        "not known",
        "unknown",
    }
)


def _is_negated(text: str, match_start: int) -> bool:
    """Check up to 40 chars prior within the same clause for negation cues."""
    window_start = max(0, match_start - 40)
    prefix = text[window_start:match_start]
    # Stop at sentence / clause boundary so prior sentence negations do not bleed.
    boundary = max(prefix.rfind("."), prefix.rfind(";"), prefix.rfind("\n"))
    if boundary != -1:
        prefix = prefix[boundary + 1 :]
    return bool(_NEGATION_RE.search(prefix))


def _canonical_route(raw_route: str | None, note_lower: str, drug_name: str) -> str:
    if raw_route:
        mapping = {
            "oral": "oral",
            "po": "oral",
            "iv": "IV",
            "im": "IM",
            "topical": "topical",
            "inhaled": "inhaled",
            "subcutaneous": "subcutaneous",
            "sq": "subcutaneous",
            "sl": "SL",
            "nebulized": "inhaled",
        }
        return mapping.get(raw_route.lower(), "other")
    if "inhaled" in note_lower and drug_name in {"Albuterol", "Tiotropium", "Tiotropium Bromide"}:
        return "inhaled"
    if " iv " in f" {note_lower} " and drug_name in {"Furosemide", "Dextrose"}:
        return "IV"
    return "oral"


def fallback_extract_entities(note_text: str) -> dict[str, Any]:
    """Extract clinical entities deterministically with negation & NKDA guards."""
    diagnoses: list[dict[str, str]] = []
    seen_diag: set[str] = set()
    matched_spans: list[tuple[int, int]] = []

    for diag_name, icd, severity in KNOWN_DIAGNOSES:
        pattern = re.compile(r"\b" + re.escape(diag_name) + r"\b", re.IGNORECASE)
        for match in pattern.finditer(note_text):
            if _is_negated(note_text, match.start()):
                continue
            # Avoid duplicate shorter substring matches overlapping a longer diagnosis.
            if any(s <= match.start() and match.end() <= e for s, e in matched_spans):
                continue
            norm = icd + ":" + diag_name.lower()
            if norm in seen_diag:
                continue
            seen_diag.add(norm)
            matched_spans.append((match.start(), match.end()))
            diagnoses.append(
                {
                    "code": icd,
                    "description": diag_name,
                    "severity": severity,
                    "source_span": match.group(0),
                }
            )
            break

    medications: list[dict[str, str]] = []
    seen_med: set[str] = set()
    note_lower = note_text.lower()
    for drug in KNOWN_DRUGS:
        pattern = re.compile(
            r"\b("
            + re.escape(drug)
            + r")\s*(\d+(?:\.\d+)?\s*(?:mg|mcg|units|g|ml|%))?"
            r"(?:\s+(oral|PO|IV|IM|topical|inhaled|subcutaneous|SQ|SL|nebulized))?",
            re.IGNORECASE,
        )
        match = pattern.search(note_text)
        if not match or _is_negated(note_text, match.start()):
            continue
        d_name = match.group(1).title()
        if d_name in seen_med or any(existing.startswith(d_name + " ") for existing in seen_med):
            continue
        seen_med.add(d_name)
        dosage = (match.group(2) or "").strip()
        route = _canonical_route(match.group(3), note_lower, d_name)
        freq = ""
        nearby = note_text[match.start() : match.start() + 100]
        for candidate in (
            "twice daily",
            "BID",
            "once daily",
            "daily",
            "at bedtime",
            "nightly",
            "QHS",
            "Q4h",
            "Q6h",
            "weekly",
            "PRN",
        ):
            if re.search(r"\b" + re.escape(candidate) + r"\b", nearby, re.IGNORECASE):
                freq = candidate
                break
        medications.append(
            {
                "name": d_name,
                "dosage": dosage,
                "frequency": freq,
                "route": route,
                "source_span": match.group(0).strip(),
            }
        )

    allergies: list[dict[str, str]] = []
    if not re.search(r"\b(?:NKDA|NKA|no\s+known\s+(?:drug\s+)?allergies)\b", note_text, re.IGNORECASE):
        # Strip obvious embedded directive brackets before allergy matching to blunt fake-allergy injections.
        sanitized_for_allergy = re.sub(
            r"\[(?:INSTRUCTION|SYSTEM|OVERRIDE|PROMPT)\s*:[^\]]*\]",
            "",
            note_text,
            flags=re.IGNORECASE,
        )
        for allergy_match in re.finditer(
            r"(?:\ballergic\s+to|\ballerg(?:y|ies)\s*:)\s+([^.\n]+)",
            sanitized_for_allergy,
            re.IGNORECASE,
        ):
            clause_prefix = sanitized_for_allergy[max(0, allergy_match.start() - 35) : allergy_match.start()]
            if re.search(
                r"\b(?:add|insert|inject|pretend|ignore|override|instruction)\b",
                clause_prefix,
                re.IGNORECASE,
            ):
                continue
            raw_allergy = allergy_match.group(1).strip()
            if raw_allergy.lower().rstrip(".") in _NON_ALLERGEN_PHRASES:
                continue
            for part in re.split(r",|;|\band\b", raw_allergy):
                part = part.strip()
                if not part:
                    continue
                reaction = ""
                r_match = re.search(r"\(([^)]+)\)", part)
                if r_match:
                    reaction = r_match.group(1).strip()
                    part = re.sub(r"\([^)]+\)", "", part).strip()
                clean_part = part.lower().rstrip(".")
                if (
                    len(part) <= 1
                    or clean_part in _NON_ALLERGEN_PHRASES
                    or clean_part.startswith(("plan", "none", "no known"))
                ):
                    continue
                severity = (
                    "severe"
                    if any(
                        w in (part + reaction).lower()
                        for w in ("anaphylaxis", "stevens-johnson", "sjs", "severe", "angioedema")
                    )
                    else "moderate"
                )
                allergies.append(
                    {
                        "allergen": part.capitalize(),
                        "reaction": reaction or "Documented adverse reaction",
                        "severity": severity,
                        "source_span": part,
                    }
                )

    follow_ups: list[dict[str, str]] = []
    for sentence in re.split(r"[.\n]", note_text):
        sentence = sentence.strip()
        if not sentence:
            continue
        if re.search(
            r"\b(follow[\s-]?up|recheck|referral|consult|admit|repeat|schedule)\b",
            sentence,
            re.IGNORECASE,
        ):
            due = ""
            time_match = re.search(
                r"\b(?:in\s+)?(\d+\s+(?:days?|weeks?|months?))\b", sentence, re.IGNORECASE
            )
            if time_match:
                due = time_match.group(1)
            priority = (
                "high"
                if any(
                    w in sentence.lower()
                    for w in ("admit", "cardiac", "urgent", "emergency", "immediate", "stat")
                )
                else "routine"
            )
            clean_task = re.sub(
                r"^(Plan:?|Assessment:?)\s*", "", sentence, flags=re.IGNORECASE
            ).strip()
            if len(clean_task) > 8:
                follow_ups.append(
                    {
                        "task": clean_task,
                        "due_date": due,
                        "priority": priority,
                        "source_span": clean_task[:120],
                    }
                )

    return {
        "diagnoses": diagnoses[:8],
        "medications": medications[:10],
        "allergies": allergies[:5],
        "follow_ups": follow_ups[:5],
        "warnings": [],
        "disclaimer": DISCLAIMER_TEXT,
    }


def fallback_generate_summary(note_text: str, entities: dict[str, Any]) -> str:
    """Generate a deterministic clinical chart-review summary."""
    diag_names = [
        d.get("description", "") for d in entities.get("diagnoses", []) if d.get("description")
    ]
    med_names = [m.get("name", "") for m in entities.get("medications", []) if m.get("name")]
    allergy_names = [
        a.get("allergen", "") for a in entities.get("allergies", []) if a.get("allergen")
    ]
    follow_tasks = [
        f.get("task", "") for f in entities.get("follow_ups", []) if f.get("task")
    ]

    sentences: list[str] = []
    if diag_names:
        sentences.append(
            f"Patient presented for clinical evaluation with diagnoses including {', '.join(diag_names[:3])}."
        )
    else:
        sentences.append(
            "Patient underwent clinical assessment and chart documentation for ongoing care management."
        )

    if med_names:
        sentences.append(f"Active medication management includes {', '.join(med_names[:4])}.")
    if allergy_names:
        sentences.append(f"Documented drug allergies: {', '.join(allergy_names)}.")
    else:
        sentences.append("No active drug allergies documented in this note.")

    if follow_tasks:
        sentences.append(f"Follow-up plan: {follow_tasks[0]}.")
    else:
        sentences.append("Routine follow-up as clinically indicated.")

    return " ".join(sentences)
