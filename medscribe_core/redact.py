"""
MedScribe Core — Local HIPAA Safe Harbor Pattern De-identification & Log Redaction.

Pure stdlib implementation. Zero network access. Zero persistent state.
NOTE: Regex/heuristic scrubbing reduces PHI exposure but does not guarantee
100% recall on arbitrary free-text clinical notes. Always require human review
before transmitting redacted text to external services.
"""
from __future__ import annotations

import re
from typing import Any

# Ordered most-specific -> least-specific to prevent partial overlap collisions.
_PHI_PATTERNS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    # Secrets / API keys (also safe for logs)
    (
        "API_KEY",
        re.compile(r"\b(?:sk-or-v1-|sk-|gsk_|ghp_|gho_|AKIA)[A-Za-z0-9_\-]{12,}\b"),
        "[REDACTED_SECRET]",
    ),
    # SSN (dashed or spaced)
    (
        "SSN",
        re.compile(r"\b(?!000|666|9\d\d)\d{3}[-\s](?!00)\d{2}[-\s](?!0000)\d{4}\b"),
        "[SSN]",
    ),
    # Email addresses
    (
        "EMAIL",
        re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"),
        "[EMAIL]",
    ),
    # URLs (may embed patient portals / tokens / MRNs)
    (
        "URL",
        re.compile(r"\bhttps?://[^\s<>\"']+"),
        "[URL]",
    ),
    # IPv4 addresses
    (
        "IP_ADDRESS",
        re.compile(
            r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b"
        ),
        "[IP]",
    ),
    # Medical Record Numbers (explicit labels)
    (
        "MRN",
        re.compile(
            r"\b(?:MRN|Medical\s+Record(?:\s+Number|\s*#)?|Patient\s+ID|Account(?:\s+Number|\s*#)?)"
            r"\s*[:#\-]?\s*[A-Z0-9][A-Z0-9\-]{3,20}\b",
            re.IGNORECASE,
        ),
        "[MRN]",
    ),
    # Health plan / device / license identifiers with explicit prefix
    (
        "ID_NUMBER",
        re.compile(
            r"\b(?:NPI|DEA|Policy|Member\s+ID|Health\s+Plan|License|Serial|VIN|Account)"
            r"\s*[:#\-]?\s*[A-Z0-9][A-Z0-9\-]{4,20}\b",
            re.IGNORECASE,
        ),
        "[ID]",
    ),
    # Explicit labeled Patient Name (e.g., "Patient Name: Jane Doe")
    (
        "PATIENT_NAME",
        re.compile(
            r"\b((?:Patient(?:\s+Name)?|Pt\.?\s+Name|Name)\s*[:\-]\s*)"
            r"[A-Z][a-zA-Z'\-]+(?:\s+[A-Z]\.?)?(?:\s+[A-Z][a-zA-Z'\-]+){1,2}\b"
        ),
        r"\1[NAME]",
    ),
    # Explicit labeled Provider / Clinician name ("Dr. Jane Smith", "Provider: John Doe")
    (
        "PROVIDER_NAME",
        re.compile(
            r"\b((?:Dr\.?|MD|DO|NP|PA)\s+)[A-Z][a-zA-Z'\-]+(?:\s+[A-Z][a-zA-Z'\-]+)?\b"
        ),
        r"\1[PROVIDER]",
    ),
    # Phone / Fax numbers (US & international formatted)
    (
        "PHONE",
        re.compile(
            r"(?<!\w)(?:\+?\d{1,3}[\s.\-]?)?\(?\d{3}\)?[\s.\-]\d{3}[\s.\-]\d{4}(?!\w)"
        ),
        "[PHONE]",
    ),
    # Labeled DOB / full calendar dates (keep clinical durations like "2 weeks")
    (
        "DOB",
        re.compile(
            r"\b((?:DOB|Date\s+of\s+Birth|Born)\s*[:\-]?\s*)"
            r"(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|"
            r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\s+\d{1,2},?\s+\d{2,4})\b",
            re.IGNORECASE,
        ),
        r"\1[DATE]",
    ),
    # ISO dates (YYYY-MM-DD)
    (
        "DATE",
        re.compile(r"\b(?:19|20)\d{2}[-/](?:0?[1-9]|1[0-2])[-/](?:0?[1-9]|[12]\d|3[01])\b"),
        "[DATE]",
    ),
    # US numeric dates (MM/DD/YYYY or MM-DD-YYYY)
    (
        "DATE",
        re.compile(r"\b(?:0?[1-9]|1[0-2])[-/](?:0?[1-9]|[12]\d|3[01])[-/](?:19|20)\d{2}\b"),
        "[DATE]",
    ),
    # Ages over 89 (HIPAA Safe Harbor requires aggregating ages > 89)
    (
        "AGE_OVER_89",
        re.compile(r"\b(?:9\d|1[01]\d)[\s\-]*(?:year[s\s\-]*old|yo|y/o|y\.o\.)\b", re.IGNORECASE),
        "[AGE_90+]",
    ),
    # Street addresses (number + street suffix)
    (
        "ADDRESS",
        re.compile(
            r"\b\d{1,6}\s+(?:[A-Z][a-zA-Z0-9.\-]+\s+){1,3}"
            r"(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Drive|Dr|Lane|Ln|Court|Ct|Way|Parkway|Pkwy)\.?\b",
            re.IGNORECASE,
        ),
        "[ADDRESS]",
    ),
    # Labeled ZIP / Postal codes (5 or 5+4)
    (
        "ZIP",
        re.compile(r"\b(ZIP(?:\s+code)?\s*[:\-]?\s*)\d{5}(?:-\d{4})?\b", re.IGNORECASE),
        r"\1[ZIP]",
    ),
)


def deidentify_text(text: str) -> dict[str, Any]:
    """
    Scrub common HIPAA Safe Harbor identifier patterns from clinical text.

    Returns:
        {
            "redacted_text": str,
            "redactions": dict[str, int],   # count per identifier class
            "total_redactions": int,
            "requires_human_review": True,
        }
    """
    if not text:
        return {
            "redacted_text": "",
            "redactions": {},
            "total_redactions": 0,
            "requires_human_review": True,
        }

    redacted = text
    counts: dict[str, int] = {}

    # Capture labeled patient names first so repeat mentions anywhere in the note are scrubbed too.
    captured_names: set[str] = set()
    patient_name_re = re.compile(
        r"\b(?:Patient(?:\s+Name)?|Pt\.?\s+Name|Name)\s*[:\-]\s*"
        r"([A-Z][a-zA-Z'\-]+(?:\s+[A-Z]\.?)?(?:\s+[A-Z][a-zA-Z'\-]+){1,2})\b"
    )
    for m in patient_name_re.finditer(text):
        name_val = m.group(1).strip()
        if len(name_val) >= 4:
            captured_names.add(name_val)

    for label, pattern, replacement in _PHI_PATTERNS:
        redacted, n = pattern.subn(replacement, redacted)
        if n > 0:
            counts[label] = counts.get(label, 0) + n

    for name_val in sorted(captured_names, key=len, reverse=True):
        repeat_re = re.compile(r"\b" + re.escape(name_val) + r"\b", re.IGNORECASE)
        redacted, n = repeat_re.subn("[NAME]", redacted)
        if n > 0:
            counts["PATIENT_NAME"] = counts.get("PATIENT_NAME", 0) + n

    return {
        "redacted_text": redacted,
        "redactions": counts,
        "total_redactions": sum(counts.values()),
        "requires_human_review": True,
    }


def redact_sensitive_log_text(message: str) -> str:
    """Scrub API keys and common PHI identifiers before writing to logs."""
    if not message:
        return ""
    return deidentify_text(message)["redacted_text"]
