# Security Policy

## Scope & Compliance Notice

MedScribe and the `medscribe-clinical-extractor` Agent Skill are **informational clinical NLP tools and prototypes**, not medical devices and not HIPAA-certified systems. They do not come with a Business Associate Agreement (BAA).

* Do **not** submit unredacted Protected Health Information (PHI) to public demos or external cloud LLMs without institutional compliance approval.
* Always verify extracted diagnoses, medications, allergies, and follow-up actions against the original source chart.

## Hardening Controls Implemented

* **Local De-identification First:** `medscribe_core/redact.py` and `skills/medscribe-clinical-extractor/scripts/deidentify_note.py` scrub common HIPAA Safe Harbor identifier patterns (including repeated patient-name mentions) in memory with zero network access before external LLM calls.
* **Indirect Prompt-Injection Defenses:** Clinical note text is wrapped in randomized XML nonce tags (`<clinical_note_<nonce>>`), matching closing tags inside input are neutralized, and `SKILL.md` declares least-privilege `allowed-tools`.
* **Strict Output Validation:** `validate_entities()` strips HTML tags and control characters, validates ICD-10-CM format, enforces ORM-aligned lengths and canonical enums, drops unexpected JSON keys, drops non-allergens (`None`, `NKDA`), and supports verbatim `source_span` grounding checks.
* **Backend API Security:** Explicit default `CORS_ORIGINS` (never wildcard with credentials), fail-closed `API_KEY` authentication for non-loopback deployments, constant-time key comparison, per-client sliding-window rate limiting, SSRF validation on LLM base URLs, `50,000`-character note length caps, security headers middleware, and redacted 500 error responses with `request_id`.
* **Dashboard XSS Prevention:** All dynamic values rendered via `unsafe_allow_html=True` are HTML-escaped with `html.escape(..., quote=True)`. Relative subprocess execution was removed from the home page.
* **Log Hygiene:** Loguru patcher scrubs API keys and PHI patterns before writing rotating logs. Malformed LLM JSON errors omit raw content previews.
* **Supply-Chain & Container Hardening:** Zero third-party dependencies inside `skills/medscribe-clinical-extractor/scripts/`, CI drift check (`scripts/sync_skill_scripts.py --check`), AST sandbox scanner (`scripts/check_skill_security.py`), `gitleaks` secret scan, non-root `appuser` containers, and `127.0.0.1` loopback port bindings in `docker-compose.yml`.

## Reporting a Vulnerability

Do not open public issues for active security vulnerabilities or leaked credentials. Contact the repository maintainer directly via GitHub private security advisory or email listed in `pyproject.toml`.

## Secret Rotation

Never commit `.env`, `backend/.env`, `*.db`, or API keys. If an API key is accidentally exposed in logs, chat transcripts, or commits, revoke and rotate it immediately in the provider console.
