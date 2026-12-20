"""
XSS-escaping and dashboard hardening regression tests.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DASHBOARD_DIR = REPO_ROOT / "dashboard"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def test_dashboard_cards_escape_xss():
    cards = _load_module("medscribe_dashboard_cards", DASHBOARD_DIR / "components" / "cards.py")
    payload = '<img src=x onerror="alert(1)">'
    rendered = cards.render_diagnosis_card(payload, code='<script>x</script>')
    assert "<img" not in rendered
    assert "<script>" not in rendered
    assert "&lt;img src=x onerror=&quot;alert(1)&quot;&gt;" in rendered


def test_dashboard_app_removes_subprocess_seed_execution():
    content = (DASHBOARD_DIR / "app.py").read_text(encoding="utf-8")
    assert "subprocess.run" not in content
    assert "../data/seed.py" not in content


def test_dashboard_entity_viewer_escapes_dynamic_html():
    content = (DASHBOARD_DIR / "pages" / "2_Entity_Viewer.py").read_text(encoding="utf-8")
    for raw_expr in (
        "{note['raw_text']}",
        "{d['description']}",
        "{m['name']}",
        "{a['allergen']}",
        "{f['task']}",
        "{summary_data['summary']}",
        "job['error_message'] +",
    ):
        assert raw_expr not in content, f"Unescaped HTML sink found: {raw_expr}"
    assert "esc(note['raw_text'])" in content
    assert "esc(summary_data['summary'])" in content


def test_dashboard_patient_records_escapes_dynamic_html():
    content = (DASHBOARD_DIR / "pages" / "1_Patient_Records.py").read_text(encoding="utf-8")
    for raw_expr in ("{name}", "{mrn}", "{provider}", '"{preview}"'):
        assert raw_expr not in content, f"Unescaped HTML sink found: {raw_expr}"
    assert "esc(name)" in content
    assert "esc(preview)" in content
