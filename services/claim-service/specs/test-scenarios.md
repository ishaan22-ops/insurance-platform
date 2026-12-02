# claim-service: Test Scenarios

Names `test_cl_tc_NN_<behaviour>`. Level: U unit (service with fake repo + fake policy client),
I integration (HTTP + SQLite + fake policy client), C contract.

| ID | Scenario | Covers | Level |
|---|---|---|---|
| CL-TC-01 | Valid submission → SUBMITTED, number format, history, event payload | AC-CLM-01, BR-CLM-10/14/17 | U, I |
| CL-TC-02 | EXPIRED / CANCELLED policy → `POLICY_NOT_ACTIVE` | BR-CLM-01, AC-CLM-02 | U |
| CL-TC-03 | Policy-service 404 → `POLICY_NOT_FOUND` | BR-CLM-01, AC-CLM-03 | U, I |
| CL-TC-04 | ₹50,000.00 without FIR accepted; ₹50,000.01 rejected `FIR_REQUIRED` | BR-CLM-02, AC-CLM-04 | U |
| CL-TC-05 | THEFT ₹10,000 without FIR → `FIR_REQUIRED` | BR-CLM-06, AC-CLM-05 | U |
| CL-TC-06 | Incident 30 days ago accepted, 31 days rejected `LATE_REPORTING` | BR-CLM-04 | U |
| CL-TC-07 | Future incident → `INCIDENT_IN_FUTURE`; before term start / in renewal gap → `INCIDENT_OUTSIDE_COVER` | BR-CLM-01, AC-CLM-06 | U |
| CL-TC-08 | Amount = IDV accepted, IDV + 0.01 rejected; THIRD_PARTY cap ₹7,50,000 | BR-CLM-03, AC-CLM-07 | U |
| CL-TC-09 | TP-only policy + OWN_DAMAGE → `COVERAGE_NOT_APPLICABLE`; + THIRD_PARTY accepted | BR-CLM-07, AC-CLM-08 | U |
| CL-TC-10 | Duplicate open claim → 409; allowed again after the first is REJECTED | BR-CLM-08, AC-CLM-09 | U, I |
| CL-TC-11 | Policy client timeout/5xx → 503, nothing stored | BR-CLM-09, AC-CLM-10 | U, I |
| CL-TC-12 | HTTP policy client: maps 200/404/500/timeout, forwards token + correlation id, uses timeout | BR-CLM-09 | U |
| CL-TC-13 | Amount > fraud threshold → review PENDING at submission; threshold configurable | BR-FRD-01a, AC-CLM-11 | U |
| CL-TC-14 | Customer sees own claims only; other's → 404; staff see all; status filter | BR-CLM-15, AC-CLM-12 | I |
| CL-TC-15 | History lists every transition oldest first with actor/role/reason | BR-CLM-14, AC-CLM-13 | U, I |
| CL-TC-16 | Every allowed transition succeeds; every disallowed one → `INVALID_STATUS_TRANSITION` | BR-CLM-11, AC-CLM-14/15 | U |
| CL-TC-17 | Reject without reason → `REASON_REQUIRED` | BR-CLM-05, AC-CLM-19 | U, I |
| CL-TC-18 | Approve before assessment → `FRAUD_ASSESSMENT_PENDING` | BR-CLM-13, AC-CLM-16 | U |
| CL-TC-19 | Approve with review PENDING → `FRAUD_REVIEW_REQUIRED`; after CLEARED → APPROVED | BR-CLM-13, AC-CLM-17 | U, I |
| CL-TC-20 | FIR-required claim: approve without valid FIR doc → `FIR_DOCUMENT_REQUIRED`; invalid FIR doc still blocks; valid FIR → approved | BR-CLM-13, AC-CLM-18 | U |
| CL-TC-21 | approved_amount default, ≤ claimed, > 0 → `INVALID_APPROVED_AMOUNT` otherwise | BR-CLM-13 | U |
| CL-TC-22 | CONFIRMED_FRAUD → REJECTED with notes + event; review when not PENDING → `FRAUD_REVIEW_NOT_PENDING` | BR-FRD-01c, AC-CLM-20 | U |
| CL-TC-23 | Customer transition / fraud review → 403 | BR-CLM-12, AC-CLM-21 | I |
| CL-TC-24 | fraud.assessed stores assessment, escalates on score ≥ 0.70 or requires_review; 0.69 does not | BR-FRD-01b, AC-CLM-22 | U |
| CL-TC-25 | fraud.assessed never downgrades a PENDING/CLEARED review; ignored for decided claims | BR-FRD-01b | U |
| CL-TC-26 | Duplicate event id applied once | BR-CLM-16, AC-CLM-23 | U, I |
| CL-TC-27 | Event for unknown claim acknowledged without error | BR-CLM-16, AC-CLM-24 | U |
| CL-TC-28 | document.validated upserts by document_id (latest result wins) | api-spec | U |
| CL-TC-29 | Consumer dispatch routes by event type, ignores unknown types | api-spec | U |
| CL-TC-30 | Health endpoint; contract shapes | api-spec | I, C |
| CL-TC-31 | Customer responses hide fraud and classification; staff responses include them | BR-CLM-18 | I |
