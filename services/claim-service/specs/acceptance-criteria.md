# claim-service: Acceptance Criteria

## Submit a claim (FR-07)

| ID | Given | When | Then |
|---|---|---|---|
| AC-CLM-01 | my ACTIVE policy and an incident 3 days ago for ₹45,000 | I submit | 201 SUBMITTED, `CLM-YYYY-NNNNNN`, history `null→SUBMITTED`, `claim.submitted` published |
| AC-CLM-02 | a policy that is EXPIRED or CANCELLED | I submit | 422 `POLICY_NOT_ACTIVE` |
| AC-CLM-03 | someone else's policy id or an unknown id | I submit | 422 `POLICY_NOT_FOUND` |
| AC-CLM-04 | ₹50,000.01 and no FIR number | I submit | 422 `FIR_REQUIRED`; with ₹50,000.00 it is accepted |
| AC-CLM-05 | a THEFT claim of any amount without an FIR number | I submit | 422 `FIR_REQUIRED` |
| AC-CLM-06 | an incident 31 days ago / in the future / before the policy started | I submit | 422 `LATE_REPORTING` / `INCIDENT_IN_FUTURE` / `INCIDENT_OUTSIDE_COVER` |
| AC-CLM-07 | an amount above the IDV | I submit | 422 `AMOUNT_EXCEEDS_COVER` |
| AC-CLM-08 | a THIRD_PARTY_ONLY policy and an OWN_DAMAGE claim | I submit | 422 `COVERAGE_NOT_APPLICABLE` |
| AC-CLM-09 | an open claim for the same policy, date and type | I submit again | 409 `DUPLICATE_CLAIM` |
| AC-CLM-10 | policy-service is down or slow | I submit | 503 `POLICY_SERVICE_UNAVAILABLE`, nothing stored |
| AC-CLM-11 | ₹1,50,000 claimed | I submit | fraud review status `PENDING` immediately |

## Track (FR-09)

| ID | Given | When | Then |
|---|---|---|---|
| AC-CLM-12 | my claims and others' | I list / fetch | only mine; others' → 404 |
| AC-CLM-13 | a claim that moved through review | I read its history | every transition with actor and reason, oldest first |

## Adjust (FR-10)

| ID | Given | When | Then |
|---|---|---|---|
| AC-CLM-14 | a SUBMITTED claim | an adjuster moves it to IN_REVIEW | 200, history + `claim.status_changed` |
| AC-CLM-15 | a SUBMITTED claim | an adjuster tries APPROVED directly / CLOSED→anything | 422 `INVALID_STATUS_TRANSITION` |
| AC-CLM-16 | an IN_REVIEW claim with no fraud assessment yet | adjuster approves | 422 `FRAUD_ASSESSMENT_PENDING` |
| AC-CLM-17 | fraud review PENDING | adjuster approves | 422 `FRAUD_REVIEW_REQUIRED`; after review `CLEARED`, approval succeeds |
| AC-CLM-18 | a ₹80,000 claim with no valid FIR document | adjuster approves | 422 `FIR_DOCUMENT_REQUIRED`; after a valid FIR `document.validated`, approval succeeds |
| AC-CLM-19 | adjuster rejects without reason | — | 422 `REASON_REQUIRED` |
| AC-CLM-20 | fraud review PENDING | adjuster records `CONFIRMED_FRAUD` | claim REJECTED with the notes as reason |
| AC-CLM-21 | I am a CUSTOMER | I try to transition my own claim | 403 |

## Events

| ID | Given | When | Then |
|---|---|---|---|
| AC-CLM-22 | `fraud.assessed` with score 0.82 | consumed | claim shows assessment + classification, review PENDING |
| AC-CLM-23 | the same event delivered twice | consumed | applied once |
| AC-CLM-24 | an event for an unknown claim | consumed | logged, acknowledged, no error |
