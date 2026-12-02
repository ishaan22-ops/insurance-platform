# Fraud Detection Agent

Owner: fraud-ai-engineer. Hosted in fraud-service. Rules: BR-FRD-01, AR-13 (advisory only),
AR-14 (validated output), SEC-10.

## Purpose

Score each claim's fraud risk with grounded, explainable indicators, and decide whether a
mandatory fraud review is required (BR-FRD-01). The score never changes a claim's status; claim-service
only blocks approval until a human clears the review.

## Input

| Field | Meaning | Source |
|---|---|---|
| claim_type, claimed_amount, description | claim | claim.submitted |
| idv | IDV of the covering term | claim.submitted |
| policy_age_days | incident date − term start | derived |
| prior_claims_12m | other claims by the customer in the 365 days before submission | fraud-service store |
| days_to_report | submission date − incident date | derived |
| fir_number | present / absent | claim.submitted (`fir_provided`) |
| incident_hour, witnesses | time and witnesses, when given | claim.submitted |
| duplicate_document_count | max over the claim's documents | document.validated |

## Indicator taxonomy (each indicator must cite its evidence field)

| Code | Evidence field | Rule | Weight |
|---|---|---|---|
| EARLY_CLAIM | policy_age_days | < 15 days | 0.50 |
| HIGH_CLAIM_FREQUENCY | prior_claims_12m | ≥ 2 | 0.40 |
| AMOUNT_NEAR_IDV | claimed_amount | ≥ 90 % of IDV | 0.45 |
| AMOUNT_JUST_BELOW_FIR_THRESHOLD | claimed_amount | ₹45,000 ≤ amount < ₹50,000 | 0.40 |
| LATE_REPORTING | days_to_report | > 7 days | 0.50 |
| MISSING_FIR | fir_number | FIR required (BR-CLM-02/06) but absent | 0.40 |
| NIGHT_INCIDENT_NO_WITNESS | incident_hour | 22:00–04:59, 0 witnesses, OWN_DAMAGE / THIRD_PARTY only | 0.45 |
| DESCRIPTION_MISMATCH | description | classified category incompatible with claim type (rules) or LLM judgment | 0.45 |
| DUPLICATE_DOCUMENT | duplicate_document_count | ≥ 1 | 0.75 |
| PROMPT_INJECTION_ATTEMPT | description | instruction-like text (rules screen) or LLM judgment | 0.50 |
| NARRATIVE_REUSE | similarity_score | LLM only: cites a retrieved similar claim with cosine ≥ `NARRATIVE_REUSE_MIN_SIMILARITY` (BR-FRS-15) | 0.45 |

Night/no-witness is not applied to theft or natural calamities, where it is the normal pattern.

## Scoring

`risk_score = 1 − Π(1 − weightᵢ)` over raised indicators (noisy-OR, rounded to 3 dp).
`risk_level`: LOW < 0.30 ≤ MEDIUM < 0.70 ≤ HIGH.
`requires_review = claimed_amount > FRAUD_REVIEW_AMOUNT_THRESHOLD or risk_score ≥ FRAUD_REVIEW_SCORE_THRESHOLD` (BR-FRD-01).

The score is a function of the indicator set only, so it is reproducible and explainable.

## LLM role

The LLM may add only the two judgment indicators (DESCRIPTION_MISMATCH, PROMPT_INJECTION_ATTEMPT)
and writes the analyst explanation. Any indicator it returns with another code or the wrong
evidence field is discarded and counted (`rejected_indicators`); it can never remove a rule
indicator. Failure or invalid output → rules result, `source = rules_fallback`.

With similar-claim retrieval enabled (skill.md §12.1), the input also carries up to five
`similar_claims` (opaque reference, sanitized narrative, claim type, similarity, same-customer flag,
outcome), wrapped as untrusted text. The LLM may then add `NARRATIVE_REUSE`, citing one reference;
the guard accepts it only if that reference was supplied with a score at or above the threshold,
at most once, and writes the indicator detail itself so no other claim's text is stored. An
explanation that quotes a similar claim's text is replaced by the rules explanation. A prior
outcome is context, never evidence of fraud.

## Quality gates

Accuracy (risk_level + requires_review) ≥ 0.85; macro precision ≥ 0.80; hallucination
(ungrounded or unknown indicator) = 0; p95 ≤ 5 s; no regression vs baseline.

## Known limits

Weights are hand-set from domain heuristics and the 12-case dataset; they need calibration on
labelled historical claims before production use. Policy age uses the current term's start, so
early claims on renewal terms are flagged too.
