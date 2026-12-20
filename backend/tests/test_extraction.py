"""
MedScribe — Entity Extraction Service Unit Tests
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from app.core.config import settings
from app.services.llm_service import (
    LLMService,
    _fallback_extract_entities,
    _fallback_generate_summary,
)


def test_heuristic_extraction():
    note = (
        "Patient has Hypertension and T2DM. Prescribed Metformin 1000mg twice daily oral. "
        "Allergic to Penicillin (rash). Follow up in 2 weeks."
    )
    entities = _fallback_extract_entities(note)
    assert any(d["description"] == "Hypertension" for d in entities["diagnoses"])
    assert any(m["name"] == "Metformin" for m in entities["medications"])
    assert any(a["allergen"] == "Penicillin" for a in entities["allergies"])
    assert len(entities["follow_ups"]) == 1


def test_heuristic_negation_and_nkda():
    note = "Denies chest pain. No history of Hypertension. Allergies: none. NKDA."
    entities = _fallback_extract_entities(note)
    assert entities["diagnoses"] == []
    assert entities["allergies"] == []


def test_heuristic_summary():
    note = "Patient has severe COPD. Prescribed Tiotropium 18mcg inhaled daily. Follow up in 1 month."
    entities = _fallback_extract_entities(note)
    summary = _fallback_generate_summary(note, entities)
    assert len(summary) > 20
    assert "COPD" in summary or "Tiotropium" in summary


def test_llm_extract_deidentifies_and_falls_back_on_malformed_json(monkeypatch):
    service = LLMService()
    monkeypatch.setattr(settings, "OPENROUTER_API_KEY", "sk-or-v1-live-mock-key-123456")
    monkeypatch.setattr(settings, "LLM_PROVIDER", "openrouter")
    monkeypatch.setattr(settings, "DEIDENTIFY_BEFORE_LLM", True)
    monkeypatch.setattr(settings, "ENABLE_LLM_RETRY", False)

    captured_messages = []

    def fake_create(**kwargs):
        captured_messages.append(kwargs["messages"])
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="NOT JSON AT ALL"))]
        )

    fake_client = MagicMock()
    fake_client.chat.completions.create.side_effect = fake_create
    monkeypatch.setattr(service, "_get_client", lambda: (fake_client, "openrouter", "mock-model"))

    note = "Patient Name: Alice Example. SSN 123-45-6789. Has Hypertension. Takes Lisinopril 10mg daily."
    entities, _, provider_used, _ = service.extract_entities(note)

    sent_prompt = captured_messages[0][1]["content"]
    assert "Alice Example" not in sent_prompt
    assert "123-45-6789" not in sent_prompt
    assert provider_used == "openrouter-fallback"
    assert any(d["description"] == "Hypertension" for d in entities["diagnoses"])


def test_llm_retries_once_on_transient_error(monkeypatch):
    service = LLMService()
    monkeypatch.setattr(settings, "OPENROUTER_API_KEY", "sk-or-v1-live-mock-key-123456")
    monkeypatch.setattr(settings, "LLM_PROVIDER", "openrouter")
    monkeypatch.setattr(settings, "ENABLE_LLM_RETRY", True)

    calls = {"n": 0}

    def flaky_create(**kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise TimeoutError("transient 429")
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content='{"diagnoses":[{"code":"I10","description":"Hypertension","severity":"moderate","source_span":"Hypertension"}],"medications":[],"allergies":[],"follow_ups":[]}'
                    )
                )
            ]
        )

    fake_client = MagicMock()
    fake_client.chat.completions.create.side_effect = flaky_create
    monkeypatch.setattr(service, "_get_client", lambda: (fake_client, "openrouter", "mock-model"))

    entities, _, provider_used, _ = service.extract_entities("Patient has Hypertension.")
    assert calls["n"] == 2
    assert provider_used == "openrouter"
    assert len(entities["diagnoses"]) == 1
