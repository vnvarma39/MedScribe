"""
MedScribe — LLM Service (Multi-Provider: OpenRouter, Groq, Ollama + Hardened Fallback)

Hardening:
    - Delegates prompts, de-identification, JSON parsing, validation, and
      negation-aware fallback to synced `app.core.medscribe_core`.
    - Scrubs HIPAA Safe Harbor patterns before sending text to external cloud LLMs.
    - Uses randomized XML nonce delimiters to mitigate indirect prompt injection.
    - Validates base URLs with `validate_llm_base_url()` (SSRF guard).
    - Reuses OpenAI HTTP client per (provider, base_url, api_key).
    - Performs at most 1 bounded jittered retry on transient API errors.
"""
from __future__ import annotations

import random
import threading
import time
from typing import Any, Dict, Optional, Tuple

from openai import OpenAI

from app.core.config import settings
from app.core.logging import logger
from app.core.medscribe_core.fallback import (
    fallback_extract_entities,
    fallback_generate_summary,
)
from app.core.medscribe_core.prompt import (
    EXTRACTION_SYSTEM_PROMPT,
    SUMMARY_SYSTEM_PROMPT,
    build_extraction_messages,
    build_summary_messages,
)
from app.core.medscribe_core.redact import deidentify_text, redact_sensitive_log_text
from app.core.medscribe_core.validate import parse_json_response, validate_entities
from app.core.security import validate_llm_base_url

# Backwards-compatible aliases for existing callers/tests
_parse_json_response = parse_json_response
_fallback_extract_entities = fallback_extract_entities
_fallback_generate_summary = fallback_generate_summary


def _normalize_extracted(raw: Dict[str, Any], source_text: str = "") -> Dict[str, Any]:
    return validate_entities(raw, source_text=source_text, require_grounding=bool(source_text))


class LLMService:
    """Multi-provider LLM service supporting OpenRouter, Groq, and Ollama."""

    def __init__(self) -> None:
        self._client: Optional[OpenAI] = None
        self._client_key: Optional[Tuple[str, str, str]] = None
        self._client_lock = threading.Lock()

    def get_provider_and_model(self) -> Tuple[str, str, str, str]:
        """Return (provider_name, base_url, api_key, model_name)."""
        provider = (settings.LLM_PROVIDER or "auto").lower().strip()

        if provider == "groq" or (provider == "auto" and settings.GROQ_API_KEY):
            return (
                "groq",
                "https://api.groq.com/openai/v1",
                settings.GROQ_API_KEY,
                settings.GROQ_MODEL or "llama-3.3-70b-versatile",
            )

        if provider == "openrouter" or (provider == "auto" and settings.OPENROUTER_API_KEY):
            return (
                "openrouter",
                "https://openrouter.ai/api/v1",
                settings.OPENROUTER_API_KEY,
                settings.OPENROUTER_MODEL or settings.LLM_MODEL or "meta-llama/llama-3.3-70b-instruct",
            )

        if provider == "ollama" or (
            provider == "auto" and not settings.OPENROUTER_API_KEY and not settings.GROQ_API_KEY
        ):
            return (
                "ollama",
                settings.OLLAMA_BASE_URL or "http://localhost:11434/v1",
                "ollama",
                settings.OLLAMA_MODEL or "llama3",
            )

        return (
            "openrouter",
            "https://openrouter.ai/api/v1",
            settings.OPENROUTER_API_KEY,
            settings.OPENROUTER_MODEL or settings.LLM_MODEL or "meta-llama/llama-3.3-70b-instruct",
        )

    def _get_client(self) -> Tuple[OpenAI, str, str]:
        provider, base_url, api_key, model = self.get_provider_and_model()
        safe_base_url = validate_llm_base_url(base_url)
        key_tuple = (provider, safe_base_url, api_key or "no-key")

        with self._client_lock:
            if self._client is None or self._client_key != key_tuple:
                headers = {}
                if provider == "openrouter":
                    headers = {
                        "HTTP-Referer": "https://github.com/vnvarma39/MedScribe",
                        "X-Title": "MedScribe",
                    }
                self._client = OpenAI(
                    base_url=safe_base_url,
                    api_key=key_tuple[2],
                    default_headers=headers,
                    timeout=25.0,
                )
                self._client_key = key_tuple
            return self._client, provider, model

    def _prepare_note_for_provider(self, note_text: str, provider: str) -> str:
        """Scrub PHI patterns before egress to external cloud providers."""
        if provider != "ollama" and settings.DEIDENTIFY_BEFORE_LLM:
            result = deidentify_text(note_text)
            if result["total_redactions"] > 0:
                logger.info(
                    "De-identified {} identifiers before {} call",
                    result["total_redactions"],
                    provider,
                )
            return result["redacted_text"]
        return note_text

    def _call_chat_with_retry(self, client: OpenAI, **kwargs: Any) -> str:
        max_attempts = 2 if settings.ENABLE_LLM_RETRY else 1
        last_exc: Optional[Exception] = None
        for attempt in range(max_attempts):
            try:
                response = client.chat.completions.create(**kwargs)
                return response.choices[0].message.content or ""
            except Exception as exc:
                last_exc = exc
                if attempt + 1 < max_attempts:
                    backoff = 0.25 + random.uniform(0.05, 0.25)
                    time.sleep(backoff)
        assert last_exc is not None
        raise last_exc

    def extract_entities(self, note_text: str) -> Tuple[Dict[str, Any], int, str, str]:
        """Extract and validate structured medical entities from a clinical note."""
        provider, _, api_key, _ = self.get_provider_and_model()

        if (not api_key or api_key in {"test-key", "sk-or-v1-your-key-here"}) and provider != "ollama":
            logger.info("Using heuristic clinical fallback extractor (no active external API key)")
            start = time.perf_counter()
            entities = fallback_extract_entities(note_text)
            duration_ms = int((time.perf_counter() - start) * 1000)
            return entities, duration_ms, "fallback-rule-based", "clinical-nlp-heuristics"

        start = time.perf_counter()
        try:
            client, provider, model = self._get_client()
            prepared_note = self._prepare_note_for_provider(note_text, provider)
            messages = build_extraction_messages(prepared_note)

            logger.info("Extracting entities via provider={} model={}", provider, model)
            raw_content = self._call_chat_with_retry(
                client,
                model=model,
                messages=messages,
                temperature=settings.LLM_TEMPERATURE,
                max_tokens=settings.LLM_MAX_TOKENS,
            )
            raw = parse_json_response(raw_content)
            entities = validate_entities(raw, source_text=prepared_note, require_grounding=True)
            duration_ms = int((time.perf_counter() - start) * 1000)
            logger.info(
                "Extraction succeeded in {} ms (provider={}, model={}, warnings={})",
                duration_ms,
                provider,
                model,
                len(entities.get("warnings", [])),
            )
            return entities, duration_ms, provider, model

        except Exception as exc:
            duration_ms = int((time.perf_counter() - start) * 1000)
            logger.warning(
                "LLM extraction failed via provider={} error_type={} detail={}. Using fallback.",
                provider,
                type(exc).__name__,
                redact_sensitive_log_text(str(exc)[:180]),
            )
            entities = fallback_extract_entities(note_text)
            return entities, duration_ms, f"{provider}-fallback", "clinical-nlp-heuristics"

    def generate_summary(self, note_text: str, entities: Dict[str, Any]) -> Tuple[str, str]:
        """Generate a professional clinical summary from note text and validated entities."""
        provider, _, api_key, _ = self.get_provider_and_model()

        if (not api_key or api_key in {"test-key", "sk-or-v1-your-key-here"}) and provider != "ollama":
            return fallback_generate_summary(note_text, entities), "clinical-nlp-heuristics"

        try:
            client, provider, model = self._get_client()
            prepared_note = self._prepare_note_for_provider(note_text, provider)
            messages = build_summary_messages(prepared_note, entities)

            logger.info("Generating summary via provider={} model={}", provider, model)
            summary = self._call_chat_with_retry(
                client,
                model=model,
                messages=messages,
                temperature=0.3,
                max_tokens=600,
            ).strip()
            if summary:
                return summary, f"{provider}:{model}"
        except Exception as exc:
            logger.warning(
                "LLM summary failed via provider={} error_type={}. Using fallback.",
                provider,
                type(exc).__name__,
            )

        return fallback_generate_summary(note_text, entities), f"{provider}-fallback:heuristics"


# ── Singleton ─────────────────────────────────────────────────────────────────
llm_service = LLMService()

__all__ = [
    "EXTRACTION_SYSTEM_PROMPT",
    "SUMMARY_SYSTEM_PROMPT",
    "LLMService",
    "_fallback_extract_entities",
    "_fallback_generate_summary",
    "_normalize_extracted",
    "_parse_json_response",
    "llm_service",
]
