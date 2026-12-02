# fraud-service: Business Rules

Traceability: FR-11 (skill.md §2); BR-FRD-01 (context/insurance-domain.md); AI design skill.md §12.
Agent specs: `app/agents/claim_classification/agent.md`, `app/agents/fraud_detection/agent.md`.

| ID | Rule | Error code (HTTP) |
|---|---|---|
| BR-FRS-01 | Every `claim.submitted` event produces exactly one initial assessment (classification + fraud score) and one `fraud.assessed` event. Redelivered events are ignored (idempotent on `event_id`). | n/a |
| BR-FRS-02 | The claim facts from `claim.submitted` are stored as a snapshot; fraud-service never calls other services to assess (assessment works while they are down). | n/a |
| BR-FRS-03 | Derived signals: `policy_age_days` = incident date − covering term start; `days_to_report` = submission date (IST) − incident date; `prior_claims_12m` = this customer's other claims submitted in the 365 days before this one; `incident_hour` from incident time. | n/a |
| BR-FRS-04 | `requires_review` follows BR-FRD-01 with thresholds `FRAUD_REVIEW_AMOUNT_THRESHOLD` (₹1,00,000) and `FRAUD_REVIEW_SCORE_THRESHOLD` (0.70); defaults must equal claim-service's. | n/a |
| BR-FRS-05 | On `document.validated` with `duplicate_count` greater than the claim's stored count, the count is raised and the claim re-assessed; a new `fraud.assessed` is published. Lower or equal counts change nothing. | n/a |
| BR-FRS-06 | Assessments are versioned: re-assessment adds a new version, history is kept. The latest version is the current one. | n/a |
| BR-FRS-07 | AI is advisory (AR-13): fraud-service never changes claim status; it publishes assessments only. | n/a |
| BR-FRS-08 | Each assessment records source (`rules` / `llm` / `rules_fallback`), model, prompt versions, tokens, cost (USD) and latency (NFR-10, skill.md §12). | n/a |
| BR-FRS-09 | `POST /fraud/assess` re-runs the assessment for a known claim (ADJUSTER, ADMIN, SYSTEM). Unknown claim → 404. | `CLAIM_NOT_FOUND` (404), `FORBIDDEN` (403) |
| BR-FRS-10 | Assessments are readable by ADJUSTER and ADMIN only (customers never see fraud scores). | `FORBIDDEN` (403), `ASSESSMENT_NOT_FOUND` (404) |
| BR-FRS-11 | `fraud.assessed` carries no PII: ids, scores, indicator codes, classification, source. | n/a |

## Similar-claim retrieval (skill.md §12.1, ADR-014/015)

All rules below apply only when `RAG_ENABLED=true`; otherwise fraud-service behaves exactly as above.

| ID | Rule | Error code (HTTP) |
|---|---|---|
| BR-FRS-12 | The index consumer (`fraud-service.narrative-index`) indexes each `claim.submitted` description: screen (`prompt_safety.screen`), redact direct identifiers, vectorize, upsert by `claim_id`. A description that is empty or too short after sanitising is skipped with a non-PII reason; not an error. Idempotent on `event_id`. | n/a |
| BR-FRS-13 | `claim.status_changed` to `APPROVED` or `REJECTED` sets that claim's outcome label; other statuses change nothing; `reason` is never stored. If the claim is not indexed yet, the latest terminal outcome waits in `pending_claim_outcomes` and is applied (then deleted) when the claim is indexed. | n/a |
| BR-FRS-14 | When the LLM is enabled, assessment retrieves at most `NARRATIVE_RETRIEVAL_TOP_K` (≤ 5) indexed narratives of the same vectorizer version with cosine ≥ `NARRATIVE_REUSE_MIN_SIMILARITY`, excluding the claim itself, ranked by score then claim id. Candidates carry an opaque per-prompt reference, sanitized text, claim type, score, `same_customer` and outcome; never claim or customer ids. | n/a |
| BR-FRS-15 | The LLM may raise `NARRATIVE_REUSE` (evidence `similarity_score`, weight 0.45) only by citing a supplied candidate reference whose score meets the threshold; anything else is rejected and counted. At most one per assessment. Outcomes never trigger or suppress it. | n/a |
| BR-FRS-16 | Retrieval failure or an unavailable store never fails an assessment: it continues without similar claims. Each assessment records `retrieval` metadata: `status` (`disabled`, `skipped`, `ok`, `empty`, `unavailable`), vectorizer version and candidate count; no candidate text or ids. | n/a |
| BR-FRS-17 | `python -m app.cli backfill-narratives` indexes stored snapshots idempotently. Backfilled entries have unknown outcomes unless status events are replayed. | n/a |
