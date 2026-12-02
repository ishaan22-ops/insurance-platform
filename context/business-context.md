# Business Context

## Who we are

A retail motor insurer in India selling private car and two-wheeler policies
directly to customers through a digital channel. The platform replaces a
paper/call-centre claims process.

## Business goals

| Goal | Measure |
|---|---|
| Faster claim settlement | Median SUBMITTED → decision < 5 working days |
| Lower fraud leakage | Fraud-flagged claims reviewed before any approval: 100 % |
| Self-service | ≥ 80 % of claims submitted without agent help |
| Trust | Customer always sees current claim status and reason for decisions |
| Compliance | Auditable decision trail for every claim |

## Customer journeys

1. **Onboard**: register, verify profile, log in.
2. **Buy**: get quote for a vehicle, purchase policy, receive confirmation.
3. **Claim**: report incident against an ACTIVE policy, upload photos /
   FIR / repair estimate, track progress, get notified of decision.
4. **Maintain**: view policies, renew before/after expiry, cancel.

## Internal journeys

1. **Adjust**: adjuster picks up SUBMITTED claims, moves to IN_REVIEW,
   reviews documents + AI fraud assessment, approves or rejects with reason.
2. **Investigate**: high-risk claims require a fraud review sign-off
   before approval.

## Mandatory business rules (non-negotiable)

| ID | Rule |
|---|---|
| BR-CLM-01 | A claim can only be submitted against a policy in **ACTIVE** state, owned by the claimant, and the incident date must fall within the policy period. |
| BR-CLM-02 | Claims with claimed amount **above ₹50,000** require an **FIR** (FIR number at submission; FIR document before approval). |
| BR-POL-01 | A **CANCELLED** policy cannot be renewed. |
| BR-FRD-01 | Fraud review is required when claimed amount is above the **configurable** `FRAUD_REVIEW_AMOUNT_THRESHOLD` (default ₹1,00,000) or the fraud risk score is at or above `FRAUD_REVIEW_SCORE_THRESHOLD` (default 0.70). A claim requiring fraud review cannot be APPROVED until the review is cleared. |

These rules are restated in `insurance-domain.md` with lifecycles, and each
service's `specs/business-rules.md` references them by ID.

## Out of scope (for now)

Payments gateway, actual premium collection, garage network integration,
surveyor scheduling, reinsurance, health/life lines.
