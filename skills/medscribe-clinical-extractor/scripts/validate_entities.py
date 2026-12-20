#!/usr/bin/env python3
"""
MedScribe Skill — Strict Clinical Entity JSON Validator CLI.

Pure Python stdlib. Zero network access. Zero persistent storage.

Usage:
    python scripts/validate_entities.py --input candidate.json --source redacted.txt --require-grounding
    cat candidate.json | python scripts/validate_entities.py --source redacted.txt --require-grounding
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
from _core.validate import parse_json_response, validate_entities  # noqa: E402


def _read_bounded(path_arg: str | None) -> str:
    if path_arg:
        data = Path(path_arg).read_bytes()
    else:
        data = sys.stdin.buffer.read(MAX_NOTE_BYTES + 1)
    if len(data) > MAX_NOTE_BYTES:
        raise ValueError(f"Input exceeds maximum allowed size of {MAX_NOTE_BYTES} bytes.")
    return data.decode("utf-8", errors="replace")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate extracted medical entities JSON against MedScribe schema."
    )
    parser.add_argument("--input", "-i", help="Candidate JSON file (defaults to stdin)")
    parser.add_argument("--source", "-s", help="Redacted source clinical note file for grounding")
    parser.add_argument(
        "--require-grounding",
        action="store_true",
        help="Drop entities not grounded in --source text",
    )
    args = parser.parse_args()

    try:
        candidate_raw = _read_bounded(args.input)
        parsed = parse_json_response(candidate_raw)
        source_text = _read_bounded(args.source) if args.source else ""
        validated = validate_entities(
            parsed,
            source_text=source_text,
            require_grounding=args.require_grounding and bool(source_text),
        )
    except Exception as exc:
        print(json.dumps({"error": type(exc).__name__, "detail": str(exc)}), file=sys.stderr)
        return 1

    print(json.dumps(validated, indent=2, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
