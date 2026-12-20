#!/usr/bin/env python3
"""
MedScribe Skill — Offline Negation-Aware Heuristic Clinical Extractor CLI.

Pure Python stdlib. Zero network access. Zero persistent storage.

Usage:
    python scripts/fallback_extract.py --input redacted.txt
    cat redacted.txt | python scripts/fallback_extract.py
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from _core.constants import MAX_NOTE_BYTES  # noqa: E402
from _core.fallback import fallback_extract_entities, fallback_generate_summary  # noqa: E402
from _core.prompt import sanitize_clinical_text  # noqa: E402
from _core.redact import deidentify_text  # noqa: E402


def _read_input(path_arg: str | None) -> str:
    if path_arg:
        raw_bytes = Path(path_arg).read_bytes()
    else:
        raw_bytes = sys.stdin.buffer.read(MAX_NOTE_BYTES + 1)
    if len(raw_bytes) > MAX_NOTE_BYTES:
        raise ValueError(f"Input exceeds maximum allowed size of {MAX_NOTE_BYTES} bytes.")
    return raw_bytes.decode("utf-8", errors="replace")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Deterministically extract entities from clinical notes offline."
    )
    parser.add_argument("--input", "-i", help="Optional path to UTF-8 text file (defaults to stdin)")
    parser.add_argument(
        "--skip-deidentify",
        action="store_true",
        help="Skip local de-identification (only when input is already verified redacted)",
    )
    args = parser.parse_args()

    try:
        raw_text = _read_input(args.input)
        cleaned = sanitize_clinical_text(raw_text)
        redaction_info = (
            {"redacted_text": cleaned, "total_redactions": 0, "redactions": {}}
            if args.skip_deidentify
            else deidentify_text(cleaned)
        )
        text = redaction_info["redacted_text"]
        entities = fallback_extract_entities(text)
        summary = fallback_generate_summary(text, entities)
        output = {
            **entities,
            "summary": summary,
            "redactions": redaction_info["redactions"],
            "total_redactions": redaction_info["total_redactions"],
            "engine": "clinical-nlp-heuristics",
        }
    except Exception as exc:
        print(json.dumps({"error": type(exc).__name__, "detail": str(exc)}), file=sys.stderr)
        return 1

    print(json.dumps(output, indent=2, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
