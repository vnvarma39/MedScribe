# TODOs

## Planned Follow-Ups

### TODO-1: Migrate Full-Text Note Search to SQLite FTS5
* **What:** Replace leading-wildcard `ClinicalNote.raw_text.ilike(f"%{search}%")` in `backend/app/api/routes/notes.py` with a SQLite FTS5 virtual table synced via triggers or SQLAlchemy hooks.
* **Why:** Leading-wildcard `ILIKE` forces a full-table scan on SQLite and degrades linearly once note counts exceed ~10k rows.
* **Pros:** Fast ranked search with prefix/phrase support; zero extra database infrastructure.
* **Cons:** Requires schema migration and FTS index maintenance on insert/update/delete.
* **Depends on / blocked by:** None (independent PR after `fix/llm-hardening-and-n-plus-one`).

### TODO-2: Optional Local NER De-identification Plugin (`presidio-analyzer`)
* **What:** Add an opt-in enterprise extra (`pip install medscribe[presidio]`) that augments `medscribe_core/redact.py` with local transformer/spaCy NER person, location, and facility detection.
* **Why:** Regex/heuristic scrubbing handles labeled names and structured identifiers well, but free-text unlabeled names/nicknames need ML-based NER for higher recall.
* **Pros:** Substantially higher PHI redaction recall while staying strictly local.
* **Cons:** Heavy dependencies (spaCy models); keep separate from the zero-dependency `skills/medscribe-clinical-extractor/` stdlib bundle.
* **Depends on / blocked by:** None (keep `medscribe_core/` stdlib-only).

### TODO-3: Linux Bind-Mount Permissions Helper for Non-Root Docker User
* **What:** Document or add an entrypoint/compose hint for host `./data` and `./logs` ownership matching non-root `appuser` UID on Linux hosts.
* **Why:** Non-root containers improve security, and Linux host bind mounts may require matching UID/GID permissions.
* **Pros:** Smooth first-run Docker experience on Linux.
* **Cons:** Minor setup note.
* **Depends on / blocked by:** `chore/container-hardening`.
