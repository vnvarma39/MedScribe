"""
MedScribe Core — Strict JSON Extraction Parser & Grounded Entity Validator.

Defends against:
    - Malformed / markdown-fenced LLM output
    - Unexpected keys or prompt-injected payloads inside JSON strings
    - HTML/script injection inside entity strings
    - Enum drift vs canonical constants
    - Column-length overflow vs ORM schema
    - Ungrounded / hallucinated entities (optional source_span verification)
"""
from __future__ import annotations

import json
import re
from typing import Any

from .constants import (
    ADMIN_ROUTES,
    DISCLAIMER_TEXT,
    MAX_FIELD_LENGTHS,
    PRIORITY_LEVELS,
    SEVERITY_LEVELS,
)

_HTML_TAG_RE = re.compile(r"<[^>]*>")
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_ICD10_RE = re.compile(r"^[A-TV-Z][0-9]{2}(?:\.[0-9A-TV-Z]{1,4})?$")
_EXPECTED_TOP_KEYS = frozenset({"diagnoses", "medications", "allergies", "follow_ups"})


def _clean_field(value: Any, max_len: int) -> str:
    if value is None:
        return ""
    text = str(value)
    text = _CONTROL_CHAR_RE.sub("", text)
    text = _HTML_TAG_RE.sub("", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:max_len]


def _normalize_enum(value: Any, allowed: tuple[str, ...], default: str) -> str:
    cleaned = _clean_field(value, 50).lower()
    allowed_map = {item.lower(): item for item in allowed}
    return allowed_map.get(cleaned, default)


def parse_json_response(content: str) -> dict[str, Any]:
    """
    Parse JSON from LLM output without leaking raw clinical content in errors.
    """
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Empty LLM response; expected JSON object.")

    cleaned = content.strip()
    if "```" in cleaned:
        match = re.search(r"```(?:json)?\s*(.*?)```", cleaned, re.DOTALL)
        if match:
            cleaned = match.group(1).strip()

    for candidate in (cleaned,):
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        try:
            parsed = json.loads(cleaned[start : end + 1])
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

    # Deliberately omit raw response preview to prevent PHI/secret leakage in logs.
    raise ValueError(f"Cannot parse JSON object from LLM response (len={len(content)}).")


def _is_grounded(
    source_span: str,
    primary_term: str,
    source_text_lower: str,
    require_grounding: bool,
) -> bool:
    if not source_text_lower:
        return True
    if source_span:
        if source_span.lower() in source_text_lower:
            return True
        if require_grounding:
            return False
    if primary_term and primary_term.lower() in source_text_lower:
        return True
    return not require_grounding


def validate_entities(
    raw: dict[str, Any],
    source_text: str = "",
    *,
    require_grounding: bool = False,
    max_per_category: int = 25,
) -> dict[str, Any]:
    """
    Validate and normalize structured medical entities.

    Unknown keys are dropped and recorded in `warnings`.
    Returns:
        {
            "diagnoses": [...],
            "medications": [...],
            "allergies": [...],
            "follow_ups": [...],
            "warnings": [...],
            "disclaimer": DISCLAIMER_TEXT,
        }
    """
    if not isinstance(raw, dict):
        raise ValueError("Extracted entities payload must be a JSON object.")

    warnings: list[str] = []
    extra_keys = sorted(k for k in raw.keys() if k not in _EXPECTED_TOP_KEYS)
    if extra_keys:
        warnings.append(f"Dropped unexpected top-level keys: {', '.join(extra_keys)}")

    source_lower = source_text.lower() if source_text else ""

    result: dict[str, Any] = {
        "diagnoses": [],
        "medications": [],
        "allergies": [],
        "follow_ups": [],
        "warnings": warnings,
        "disclaimer": DISCLAIMER_TEXT,
    }

    for item in (raw.get("diagnoses") or [])[:max_per_category]:
        if not isinstance(item, dict):
            warnings.append("Dropped non-object diagnosis entry")
            continue
        desc = _clean_field(item.get("description"), MAX_FIELD_LENGTHS["diagnosis_description"])
        if not desc:
            continue
        raw_code = _clean_field(item.get("code"), MAX_FIELD_LENGTHS["diagnosis_code"]).upper()
        code = raw_code if (raw_code and _ICD10_RE.match(raw_code)) else ""
        if raw_code and not code:
            warnings.append(f"Cleared invalid ICD-10 code format for diagnosis '{desc[:40]}'")
        span = _clean_field(item.get("source_span"), MAX_FIELD_LENGTHS["source_span"])
        if not _is_grounded(span, desc, source_lower, require_grounding):
            warnings.append(f"Dropped ungrounded diagnosis '{desc[:40]}'")
            continue
        entry: dict[str, str] = {
            "code": code,
            "description": desc,
            "severity": _normalize_enum(item.get("severity"), SEVERITY_LEVELS, "unknown"),
        }
        if span:
            entry["source_span"] = span
        result["diagnoses"].append(entry)

    for item in (raw.get("medications") or [])[:max_per_category]:
        if not isinstance(item, dict):
            warnings.append("Dropped non-object medication entry")
            continue
        name = _clean_field(item.get("name"), MAX_FIELD_LENGTHS["medication_name"])
        if not name:
            continue
        span = _clean_field(item.get("source_span"), MAX_FIELD_LENGTHS["source_span"])
        if not _is_grounded(span, name, source_lower, require_grounding):
            warnings.append(f"Dropped ungrounded medication '{name[:40]}'")
            continue
        route_raw = _clean_field(item.get("route"), MAX_FIELD_LENGTHS["medication_route"])
        route = _normalize_enum(route_raw, ADMIN_ROUTES, "other") if route_raw else ""
        entry = {
            "name": name,
            "dosage": _clean_field(item.get("dosage"), MAX_FIELD_LENGTHS["medication_dosage"]),
            "frequency": _clean_field(
                item.get("frequency"), MAX_FIELD_LENGTHS["medication_frequency"]
            ),
            "route": route,
        }
        if span:
            entry["source_span"] = span
        result["medications"].append(entry)

    _non_allergens = frozenset({"none", "nkda", "nka", "no known allergies", "no known drug allergies"})
    for item in (raw.get("allergies") or [])[:max_per_category]:
        if not isinstance(item, dict):
            warnings.append("Dropped non-object allergy entry")
            continue
        allergen = _clean_field(item.get("allergen"), MAX_FIELD_LENGTHS["allergen"])
        if not allergen or allergen.lower() in _non_allergens:
            continue
        span = _clean_field(item.get("source_span"), MAX_FIELD_LENGTHS["source_span"])
        if not _is_grounded(span, allergen, source_lower, require_grounding):
            warnings.append(f"Dropped ungrounded allergy '{allergen[:40]}'")
            continue
        entry = {
            "allergen": allergen,
            "reaction": _clean_field(item.get("reaction"), MAX_FIELD_LENGTHS["allergy_reaction"]),
            "severity": _normalize_enum(item.get("severity"), SEVERITY_LEVELS, "unknown"),
        }
        if span:
            entry["source_span"] = span
        result["allergies"].append(entry)

    for item in (raw.get("follow_ups") or [])[:max_per_category]:
        if not isinstance(item, dict):
            warnings.append("Dropped non-object follow-up entry")
            continue
        task = _clean_field(item.get("task"), MAX_FIELD_LENGTHS["follow_up_task"])
        if not task:
            continue
        span = _clean_field(item.get("source_span"), MAX_FIELD_LENGTHS["source_span"])
        if not _is_grounded(span, task[:30], source_lower, require_grounding):
            warnings.append(f"Dropped ungrounded follow-up '{task[:40]}'")
            continue
        entry = {
            "task": task,
            "due_date": _clean_field(item.get("due_date"), MAX_FIELD_LENGTHS["follow_up_due_date"]),
            "priority": _normalize_enum(item.get("priority"), PRIORITY_LEVELS, "routine"),
        }
        if span:
            entry["source_span"] = span
        result["follow_ups"].append(entry)

    return result
