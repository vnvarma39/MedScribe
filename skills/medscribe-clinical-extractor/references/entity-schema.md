# MedScribe Entity Schema Reference

Strict JSON contract enforced by `scripts/validate_entities.py`. Unknown top-level keys are dropped and reported in `warnings`.

```json
{
  "diagnoses": [
    {
      "code": "I10",
      "description": "Essential Hypertension",
      "severity": "moderate",
      "source_span": "Essential Hypertension"
    }
  ],
  "medications": [
    {
      "name": "Lisinopril",
      "dosage": "10mg",
      "frequency": "once daily",
      "route": "oral",
      "source_span": "Lisinopril 10mg oral once daily"
    }
  ],
  "allergies": [
    {
      "allergen": "Penicillin",
      "reaction": "hives",
      "severity": "severe",
      "source_span": "Allergic to Penicillin (hives)"
    }
  ],
  "follow_ups": [
    {
      "task": "Repeat BMP and recheck blood pressure",
      "due_date": "4 weeks",
      "priority": "routine",
      "source_span": "Repeat BMP and recheck blood pressure in 4 weeks"
    }
  ]
}
```

## Allowed Enum Values

* **`severity`** (diagnoses & allergies): `mild` | `moderate` | `severe` | `life-threatening` | `unknown`
* **`route`** (medications): `oral` | `IV` | `IM` | `subcutaneous` | `topical` | `inhaled` | `SL` | `other`
* **`priority`** (follow_ups): `high` | `medium` | `low` | `routine`

## Field Constraints

| Field | Max Length | Rule |
|---|---|---|
| `diagnoses[].code` | 20 | Valid ICD-10-CM format (`^[A-TV-Z][0-9]{2}(\.[0-9A-TV-Z]{1,4})?$`) or `""` |
| `diagnoses[].description` | 500 | Plain text; HTML stripped |
| `medications[].name` | 200 | Generic or exact brand drug name as written |
| `medications[].dosage` | 100 | Exact amount and unit |
| `medications[].frequency` | 100 | As documented |
| `allergies[].allergen` | 200 | Drops non-allergens: `none`, `NKDA`, `NKA`, `no known drug allergies` |
| `allergies[].reaction` | 300 | Plain text; HTML stripped |
| `follow_ups[].task` | 500 | Concrete follow-up action |
| `follow_ups[].due_date` | 100 | ISO date or relative timeframe (`2 weeks`) |
| `*.source_span` | 300 | Exact verbatim quote from the redacted source note |

## Output Envelope Added by Validator

* `warnings`: `string[]` listing dropped keys, invalid ICD-10 codes, HTML removals, or ungrounded entries.
* `disclaimer`: Non-negotiable informational-only notice.
