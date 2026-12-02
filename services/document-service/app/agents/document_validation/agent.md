# Document Validation Agent

Owner: fraud-ai-engineer. Hosted in document-service. Spec rules: BR-DOC-12..15, SEC-10, AR-13/14.

## Purpose

Decide whether an uploaded claim document is what the customer says it is and whether it is
consistent with the claim, so adjusters see problems before they review, and claim-service's FIR
gate (BR-CLM-13) only opens for a genuine FIR.

## Input

| Field | Source |
|---|---|
| declared_type | upload form |
| mime_type | magic-byte detection |
| extracted_text | PDF text (≤ 20 pages / 20,000 chars); empty for images |
| claim_context.registration_number, incident_date | claim-service snapshot |
| claim_context.customer_name | customer-service (optional) |
| file bytes | sent to the LLM as an image or PDF block when AI is enabled |

## Output (schema-validated)

`is_valid` (no issues), `detected_type`, `issues[]` (fixed vocabulary), `confidence`, `source`
(`rules` | `llm` | `rules_fallback`), `explanation`, model, tokens, cost, latency.

## Design: rules first, LLM second

1. **Injection screen** (`insurance_common.prompt_safety`): instruction-like sentences are removed
   before any rule looks at the text.
2. **Deterministic rules** (always run):
   - type detection from keywords (FIR, RC, licence, estimate); an image declared VEHICLE_PHOTO is a photo;
   - no readable text on a non-photo → `UNREADABLE`, type OTHER;
   - detected ≠ declared → `TYPE_MISMATCH`;
   - registration numbers present but none is the claim's → `VEHICLE_MISMATCH`;
   - licence validity date before incident → `EXPIRED`;
   - FIR / estimate dated before incident → `DATE_INCONSISTENT`;
   - named owner / holder / complainant shares no name with the customer → `NAME_MISMATCH`.
3. **LLM** (when enabled): sees the actual file, can add issues (notably `SUSPECTED_TAMPERING`)
   and identify documents the rules could not read. Merge policy:
   - text was extracted → issues = rules ∪ LLM; detected type from rules unless rules said OTHER;
   - no text (scans, photos) → the LLM's reading replaces the rules result;
   - LLM output outside the vocabulary, refusal, timeout or error → rules result, `source = rules_fallback`.

The LLM can never clear an issue the rules found in extracted text.

## Quality gates (tests/ai-evals)

| Metric | Gate |
|---|---|
| Accuracy (is_valid + detected_type both correct) | ≥ 0.85 |
| Macro precision (is_valid) | ≥ 0.80 |
| Hallucination rate (labels / issue codes outside vocabulary) | 0 |
| p95 latency | ≤ 5 s |
| Regression vs baseline | none |

## Known limits

- Images have no OCR in the rules path; without the LLM a scanned FIR is `UNREADABLE`.
- Name matching is token-based; transliteration variants (e.g. "Mohd" / "Mohammed") will mismatch.
