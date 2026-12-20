# PHI Redaction & Data-Handling Policy

## Mandatory Rule

`scripts/deidentify_note.py` scrubs common HIPAA Safe Harbor identifier classes **locally in memory** using Python stdlib regexes (zero network calls, zero disk writes):

1. API keys / secrets (`sk-or-v1-...`, `gsk_...`, `ghp_...`, `AKIA...`)
2. Social Security Numbers (`[SSN]`)
3. Email addresses (`[EMAIL]`)
4. URLs (`[URL]`)
5. IPv4 addresses (`[IP]`)
6. Medical Record Numbers / Patient IDs / Account Numbers (`[MRN]`)
7. Health plan / NPI / DEA / License / Policy / Device IDs (`[ID]`)
8. Labeled patient names (`Patient Name: ...` -> `[NAME]`)
9. Clinician names (`Dr. ...`, `MD`, `DO`, `NP`, `PA` -> `[PROVIDER]`)
10. Phone and fax numbers (`[PHONE]`)
11. Dates of birth and full calendar dates (`[DATE]`, preserving clinical intervals like `2 weeks`)
12. Ages over 89 (`[AGE_90+]`)
13. Street addresses (`[ADDRESS]`)
14. Labeled ZIP / postal codes (`[ZIP]`)

## Known Limitations (Be Honest with Users)

Regex scrubbing does **not** guarantee 100% recall on free-text notes (for example, unlabeled nicknames, rare hospital names, family member names, or misspelled identifiers). Always:

1. Show the user the `redactions` counts returned by `deidentify_note.py`.
2. Ask the user to confirm the redacted text contains no remaining identifiers before sending any query outside the local host.
3. For regulated production healthcare workloads, recommend a HIPAA-compliant deployment with a signed BAA, enterprise NLP de-identification (e.g., Presidio + human QA), KMS encryption at rest, audit logging, and RBAC.
