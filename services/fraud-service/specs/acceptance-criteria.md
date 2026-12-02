# fraud-service: Acceptance Criteria

| ID | Given | When | Then |
|---|---|---|---|
| AC-FRS-01 | a new claim | `claim.submitted` arrives | assessment v1 stored; `fraud.assessed` published with score, level, review flag, classification |
| AC-FRS-02 | the same event delivered twice | consumed | one assessment, one published event |
| AC-FRS-03 | a claim filed 6 days into the policy at 23:00 with no witnesses | assessed | HIGH risk, indicators EARLY_CLAIM + NIGHT_INCIDENT_NO_WITNESS, review required |
| AC-FRS-04 | a ₹1,20,000 claim with no indicators | assessed | LOW risk, review required (amount threshold) |
| AC-FRS-05 | a customer's third claim within a year | assessed | HIGH_CLAIM_FREQUENCY raised |
| AC-FRS-06 | a document reused from another claim | `document.validated` with duplicate_count 1 | version 2 with DUPLICATE_DOCUMENT, new event |
| AC-FRS-07 | an adjuster | requests re-assessment / reads assessments | new version / latest + history |
| AC-FRS-08 | a customer | reads assessments | 403 |
| AC-FRS-09 | LLM enabled but timing out | assessed | rules result, `source = rules_fallback`, event still published |
| AC-FRS-10 | an LLM answer with an ungrounded indicator | assessed | that indicator discarded and counted; others kept |
