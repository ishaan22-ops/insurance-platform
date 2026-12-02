# claim-service: Business Rules

Traceability: FR-07, FR-09, FR-10 (skill.md §2); claim lifecycle and BR-CLM-01..05, BR-FRD-01
from `context/insurance-domain.md`. Dates are IST business dates (as policy-service).

## Submission

| ID | Rule | Error code (HTTP) |
|---|---|---|
| BR-CLM-01 | The policy must exist, be owned by the claimant, have effective status **ACTIVE**, and the incident date must fall inside one of its terms. The incident date cannot be in the future. | `POLICY_NOT_FOUND`, `POLICY_NOT_ACTIVE`, `INCIDENT_OUTSIDE_COVER`, `INCIDENT_IN_FUTURE` (422) |
| BR-CLM-02 | Claimed amount **above ₹50,000** requires an `fir_number` at submission, and a valid `FIR` document before approval. Exactly ₹50,000 does not. | `FIR_REQUIRED` (422), `FIR_DOCUMENT_REQUIRED` (422) |
| BR-CLM-03 | Claimed amount must be > 0. Own-damage claim types (all except THIRD_PARTY) are capped at the IDV of the term covering the incident date; THIRD_PARTY claims are capped at ₹7,50,000 (third-party property damage limit). | `VALIDATION_ERROR` (422), `AMOUNT_EXCEEDS_COVER` (422) |
| BR-CLM-04 | Claim must be submitted within **30 days** of the incident date. | `LATE_REPORTING` (422) |
| BR-CLM-06 | **THEFT** claims always require an FIR (number at submission, document before approval), whatever the amount. | `FIR_REQUIRED` (422), `FIR_DOCUMENT_REQUIRED` (422) |
| BR-CLM-07 | A THIRD_PARTY_ONLY policy only covers `THIRD_PARTY` claims. | `COVERAGE_NOT_APPLICABLE` (422) |
| BR-CLM-08 | One open claim per policy + incident date + claim type. "Open" = not REJECTED or CLOSED. | `DUPLICATE_CLAIM` (409) |
| BR-CLM-09 | If policy-service cannot be reached within the 3 s timeout or returns 5xx, the claim is **not** accepted. | `POLICY_SERVICE_UNAVAILABLE` (503) |
| BR-CLM-10 | Claim number format `CLM-YYYY-NNNNNN` (year of submission + unique random 6 digits). | n/a |

## Lifecycle

| ID | Rule | Error code (HTTP) |
|---|---|---|
| BR-CLM-11 | Allowed transitions: SUBMITTED→IN_REVIEW, SUBMITTED→REJECTED, IN_REVIEW→APPROVED, IN_REVIEW→REJECTED, APPROVED→CLOSED, REJECTED→CLOSED. Anything else is rejected. | `INVALID_STATUS_TRANSITION` (422) |
| BR-CLM-12 | Only ADJUSTER or ADMIN may transition a claim or record a fraud review. | `FORBIDDEN` (403) |
| BR-CLM-05 | Rejection requires a reason (3–1000 chars). | `REASON_REQUIRED` (422) |
| BR-CLM-13 | Approval requires, in this order: (a) a fraud assessment has been received; (b) fraud review is not PENDING; (c) FIR document present and valid when BR-CLM-02/06 apply. `approved_amount` defaults to the claimed amount and must be > 0 and ≤ claimed amount. | `FRAUD_ASSESSMENT_PENDING`, `FRAUD_REVIEW_REQUIRED`, `FIR_DOCUMENT_REQUIRED`, `INVALID_APPROVED_AMOUNT` (422) |
| BR-CLM-14 | Every transition is recorded in status history with from, to, actor id, actor role, reason, timestamp (NFR-09). Submission is recorded as `null → SUBMITTED`. | n/a |

## Fraud review (BR-FRD-01)

| ID | Rule | Error code (HTTP) |
|---|---|---|
| BR-FRD-01a | At submission, `fraud_review_status = PENDING` if claimed amount > `FRAUD_REVIEW_AMOUNT_THRESHOLD` (default ₹1,00,000, configurable); otherwise `NOT_REQUIRED`. | n/a |
| BR-FRD-01b | On `fraud.assessed`, if `requires_review` is true or `risk_score ≥ FRAUD_REVIEW_SCORE_THRESHOLD` (default 0.70, configurable), status moves NOT_REQUIRED → PENDING. Assessments only escalate, never clear a review. Assessments for APPROVED/REJECTED/CLOSED claims are stored but change nothing. | n/a |
| BR-FRD-01c | An adjuster records the review outcome: `CLEARED` (approval may proceed) or `CONFIRMED_FRAUD` (claim moves to REJECTED with the notes as reason). Only allowed while review is PENDING and the claim is SUBMITTED or IN_REVIEW. | `FRAUD_REVIEW_NOT_PENDING` (422) |

## Access

| ID | Rule | Error code (HTTP) |
|---|---|---|
| BR-CLM-15 | Only CUSTOMER may submit. Customers see only their own claims (404 otherwise). ADJUSTER, ADMIN and SYSTEM may read any claim. | `FORBIDDEN` (403), `CLAIM_NOT_FOUND` (404) |
| BR-CLM-18 | Fraud data (`fraud`, `classification`) is returned only to staff; customer responses carry `null` for both (consistent with BR-FRS-10 and BR-NOT-03). | n/a |

## Events

| ID | Rule |
|---|---|
| BR-CLM-16 | Consumers are idempotent: an `event_id` already processed is ignored (AR-07). Events for unknown claims are logged and acknowledged (no retry loop). |
| BR-CLM-17 | `claim.submitted` and `claim.status_changed` are published after commit; money as 2-dp strings; no contact PII. |
