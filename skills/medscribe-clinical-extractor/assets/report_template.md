# MedScribe Clinical Extraction Report

> **Disclaimer:** {{DISCLAIMER}}
> **Privacy Check:** {{TOTAL_REDACTIONS}} identifier pattern(s) scrubbed locally. Human review required before external sharing.

## Executive Chart Summary
{{SUMMARY_3_TO_5_SENTENCES}}

## Diagnoses
| Condition | ICD-10 | Severity | Verbatim Quote (`source_span`) |
|---|---|---|---|
| {{DESCRIPTION}} | {{CODE}} | {{SEVERITY}} | "{{SOURCE_SPAN}}" |

## Medications
| Medication | Dosage | Frequency | Route | Verbatim Quote (`source_span`) |
|---|---|---|---|---|
| {{NAME}} | {{DOSAGE}} | {{FREQUENCY}} | {{ROUTE}} | "{{SOURCE_SPAN}}" |

## Allergies
| Allergen | Reaction | Severity | Verbatim Quote (`source_span`) |
|---|---|---|---|
| {{ALLERGEN}} | {{REACTION}} | {{SEVERITY}} | "{{SOURCE_SPAN}}" |

## Follow-Up Actions
| Task | Timeframe / Due | Priority | Verbatim Quote (`source_span`) |
|---|---|---|---|
| {{TASK}} | {{DUE_DATE}} | {{PRIORITY}} | "{{SOURCE_SPAN}}" |

## Validation Warnings
{{WARNINGS_OR_NONE}}

## Optional Public-Data Enrichment (Opt-In Only)
_Not executed unless user explicitly approved generic term lookups._
