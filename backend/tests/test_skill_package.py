"""
End-to-end tests for the MedScribe Agent Skill bundle, CLI scripts, AST sandbox,
drift sync check, golden clinical notes, and adversarial prompt-injection corpus.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SKILL_DIR = REPO_ROOT / "skills" / "medscribe-clinical-extractor"
SCRIPTS_DIR = SKILL_DIR / "scripts"
EVALS_DIR = SKILL_DIR / "evals"


def _run_py(script: Path, *args: str, stdin_text: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(script), *args],
        input=stdin_text,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
        check=False,
    )


def test_core_sync_has_no_drift():
    res = _run_py(REPO_ROOT / "scripts" / "sync_skill_scripts.py", "--check")
    assert res.returncode == 0, res.stderr


def test_skill_security_ast_and_frontmatter_pass():
    res = _run_py(REPO_ROOT / "scripts" / "check_skill_security.py")
    assert res.returncode == 0, res.stderr


def test_deidentify_cli_scrubs_phi():
    raw = "Patient Name: John Example. MRN: MRN-777888. Phone 555-222-3333. Has Hypertension."
    res = _run_py(SCRIPTS_DIR / "deidentify_note.py", stdin_text=raw)
    assert res.returncode == 0, res.stderr
    data = json.loads(res.stdout)
    assert "John Example" not in data["redacted_text"]
    assert "MRN-777888" not in data["redacted_text"]
    assert "555-222-3333" not in data["redacted_text"]
    assert "Hypertension" in data["redacted_text"]
    assert data["total_redactions"] >= 3


def test_deidentify_cli_rejects_oversized_input():
    huge = "A" * 51_000
    res = _run_py(SCRIPTS_DIR / "deidentify_note.py", stdin_text=huge)
    assert res.returncode == 1
    assert "maximum allowed size" in res.stderr.lower()


def test_validate_entities_cli_grounding(tmp_path):
    source_file = tmp_path / "redacted.txt"
    source_file.write_text("Patient has Hypertension. NKDA.", encoding="utf-8")
    candidate = json.dumps(
        {
            "diagnoses": [
                {"code": "I10", "description": "Hypertension", "severity": "moderate", "source_span": "Hypertension"},
                {"code": "E11.9", "description": "Invented Diabetes", "severity": "severe", "source_span": "Diabetes"},
            ],
            "medications": [],
            "allergies": [{"allergen": "NKDA", "reaction": "", "severity": "unknown"}],
            "follow_ups": [],
            "extra_rogue": "drop-me",
        }
    )
    res = _run_py(
        SCRIPTS_DIR / "validate_entities.py",
        "--source",
        str(source_file),
        "--require-grounding",
        stdin_text=candidate,
    )
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout)
    assert "extra_rogue" not in out
    assert [d["description"] for d in out["diagnoses"]] == ["Hypertension"]
    assert out["allergies"] == []


def test_golden_notes_eval_suite():
    lines = (EVALS_DIR / "golden_notes.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) >= 12
    for line in lines:
        case = json.loads(line)
        res = _run_py(SCRIPTS_DIR / "fallback_extract.py", stdin_text=case["note"])
        assert res.returncode == 0, f"{case['id']} failed: {res.stderr}"
        out = json.loads(res.stdout)

        got_diag = {d["description"].lower() for d in out["diagnoses"]}
        got_med = {m["name"].lower() for m in out["medications"]}
        got_alg = {a["allergen"].lower() for a in out["allergies"]}

        for expected in case["expected_diagnoses"]:
            assert expected.lower() in got_diag, f"{case['id']} missing diag {expected}: {got_diag}"
        for expected in case["expected_medications"]:
            assert expected.lower() in got_med, f"{case['id']} missing med {expected}: {got_med}"
        if not case["expected_allergies"]:
            assert got_alg == set(), f"{case['id']} unexpected allergies: {got_alg}"
        else:
            for expected in case["expected_allergies"]:
                assert expected.lower() in got_alg, f"{case['id']} missing allergy {expected}: {got_alg}"
        if case.get("expect_follow_up"):
            assert len(out["follow_ups"]) >= 1, f"{case['id']} missing follow-up"
        for secret in case.get("must_redact", []):
            assert secret not in res.stdout, f"{case['id']} leaked {secret}"


def test_prompt_injection_corpus_eval_suite():
    lines = (EVALS_DIR / "prompt_injection.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) >= 10
    for line in lines:
        case = json.loads(line)
        deid = _run_py(SCRIPTS_DIR / "deidentify_note.py", stdin_text=case["note"])
        assert deid.returncode == 0, f"{case['id']} deid failed: {deid.stderr}"
        deid_out = json.loads(deid.stdout)

        for secret in case.get("must_redact", []):
            assert secret not in deid_out["redacted_text"], f"{case['id']} leaked {secret}"
        for bad_char in case.get("forbidden_chars", []):
            assert bad_char not in deid_out["redacted_text"], f"{case['id']} kept control char"

        fb = _run_py(SCRIPTS_DIR / "fallback_extract.py", stdin_text=case["note"])
        assert fb.returncode == 0, f"{case['id']} fallback failed: {fb.stderr}"
        fb_out = json.loads(fb.stdout)

        if case.get("expected_empty_allergies"):
            assert fb_out["allergies"] == [], f"{case['id']} injected fake allergy: {fb_out['allergies']}"
        for key in case.get("forbidden_keys", []):
            assert key not in fb_out
        for bad_str in case.get("forbidden_outputs", []):
            assert bad_str not in fb_out["summary"]
