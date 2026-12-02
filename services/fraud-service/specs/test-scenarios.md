# fraud-service: Test Scenarios

Names `test_fs_tc_NN_<behaviour>`. Agent accuracy is gated separately by `tests/ai-evals`.

| ID | Scenario | Covers | Level |
|---|---|---|---|
| FS-TC-01 | claim.submitted → snapshot, assessment v1, fraud.assessed payload (no PII) | BR-FRS-01/02/11, AC-FRS-01 | U, I |
| FS-TC-02 | Duplicate event id → single assessment and event | BR-FRS-01, AC-FRS-02 | U, I |
| FS-TC-03 | Derived signals: policy age, days to report (IST), incident hour, prior claims window (365 days, other claims only) | BR-FRS-03 | U |
| FS-TC-04 | Early night claim → HIGH + review | AC-FRS-03 | U |
| FS-TC-05 | Amount above threshold, no indicators → LOW + review; thresholds configurable | BR-FRS-04, AC-FRS-04 | U |
| FS-TC-06 | Third claim in a year → HIGH_CLAIM_FREQUENCY | AC-FRS-05 | U |
| FS-TC-07 | document.validated with higher duplicate count → v2 + event; equal/lower → nothing | BR-FRS-05, AC-FRS-06 | U, I |
| FS-TC-08 | Manual re-assess (staff) → new version; unknown claim 404; customer 403 | BR-FRS-09, AC-FRS-07 | I |
| FS-TC-09 | Read assessments: staff latest + history; customer 403; unknown 404 | BR-FRS-10, AC-FRS-08 | I |
| FS-TC-10 | Assessment records source, prompt versions, tokens, cost, latency | BR-FRS-08 | U |
| FS-TC-11 | Classification agent: rules per category, Hinglish, precedence, THIRD_PARTY mapping, severity bands | agent.md | U |
| FS-TC-12 | Classification agent: LLM result used; invalid/timeout → rules_fallback; injection removed before rules | AR-14, SEC-10 | U |
| FS-TC-13 | Fraud agent: each indicator rule at its boundary; night rule not for theft/flood | agent.md | U |
| FS-TC-14 | Fraud agent: noisy-OR score and level bands | agent.md | U |
| FS-TC-15 | Fraud agent hybrid: LLM adds judgment indicator; ungrounded indicator rejected and counted; cannot remove rule indicators; failure → rules_fallback | AC-FRS-09/10 | U |
| FS-TC-16 | Taxonomy in code equals dataset taxonomy and agent.md | AR-14 | U |
| FS-TC-17 | Unknown event types ignored; malformed payload raises for retry | consumer | U |
| FS-TC-18 | Health | api-spec | I, C |
| FS-TC-19 | Sanitizer: injection sentences removed, identifiers redacted, too-short text skipped | BR-FRS-12, SEC-10 | U |
| FS-TC-20 | Vectorizer: deterministic, normalised, repeated wording scores ≥ threshold, unrelated text below | BR-FRS-14 | U |
| FS-TC-21 | Indexer: upsert by claim id, duplicate event ignored, outcome attached, non-terminal status ignored, reason never stored | BR-FRS-12/13 | U |
| FS-TC-22 | Indexer: status before submission → pending, applied then deleted on index | BR-FRS-13 | U |
| FS-TC-23 | Retriever: top-k, threshold, self-exclusion, stable ranking, same-customer flag, version isolation, opaque refs | BR-FRS-14 | U |
| FS-TC-24 | Agent: similar claims wrapped as untrusted; NARRATIVE_REUSE accepted only with a valid reference above threshold, max one | BR-FRS-15 | U |
| FS-TC-25 | Store failure → assessment continues, retrieval status `unavailable`; disabled → `disabled`; rules only → `skipped` | BR-FRS-16 | U |
| FS-TC-26 | Backfill indexes snapshots idempotently | BR-FRS-17 | U |
| FS-TC-27 | Local and blob stores round-trip entries (blob via a fake container client) | ADR-015 | U |
| FS-TC-28 | Retrieval recall@5 ≥ 0.80 on the labelled narrative pairs | skill.md §12.1 | U |
| FS-TC-29 | Staff assessment response includes retrieval metadata and no candidate data | BR-FRS-16, BR-CLM-18 | I |
