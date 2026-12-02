# claim-service: API Specification

Base URL `http://localhost:8003`, prefix `/api/v1`, JWT Bearer except `/health`. Shared error
envelope, correlation ID, unknown-field rejection, money as 2-dp strings (as policy-service).

## Schemas

### ClaimSubmission (request)

| Field | Type | Rules |
|---|---|---|
| policy_id | string | `^[A-Za-z0-9-]{1,36}$` (it is placed in an outbound URL) |
| claim_type | enum | `OWN_DAMAGE`, `THEFT`, `FIRE`, `NATURAL_CALAMITY`, `THIRD_PARTY`, `GLASS` |
| incident_date | date | BR-CLM-01, BR-CLM-04 |
| incident_location | string | 3–200 chars |
| description | string | 10–2000 chars |
| claimed_amount | decimal | > 0, ≤ 10,000,000, max 2 dp |
| fir_number | string \| null | 3–50 chars; required per BR-CLM-02/06 |
| incident_time | time `HH:MM` \| null | local time of incident (fraud signal) |
| witness_count | int \| null | 0–50 (fraud signal) |

### Claim (response)

```json
{
  "id": "uuid", "claim_number": "CLM-2026-104233", "customer_id": "uuid",
  "policy_id": "uuid", "policy_number": "MOT-2026-482913",
  "vehicle_registration_number": "MH12AB1234",
  "claim_type": "OWN_DAMAGE", "incident_date": "2026-11-28", "incident_time": "18:40",
  "witness_count": 2, "incident_location": "FC Road, Pune",
  "description": "Rear-ended at a signal...", "claimed_amount": "45000.00", "approved_amount": null,
  "fir_number": null, "status": "SUBMITTED",
  "fraud": { "review_status": "NOT_REQUIRED", "assessed": false, "risk_score": null,
             "risk_level": null, "source": null },
  "classification": null,
  "documents": [ { "document_id": "uuid", "document_type": "FIR", "is_valid": true, "issues": [] } ],
  "decision_reason": null,
  "created_at": "...", "updated_at": "..."
}
```

`fraud.review_status` ∈ `NOT_REQUIRED`, `PENDING`, `CLEARED`, `CONFIRMED_FRAUD`.
`classification` is `{ "category": "...", "severity": "..." }` once assessed.
Both `fraud` and `classification` are `null` when the caller is a CUSTOMER (BR-CLM-18).

### StatusHistoryEntry

`{ "from_status": null, "to_status": "SUBMITTED", "actor_id": "uuid", "actor_role": "CUSTOMER", "reason": null, "created_at": "..." }`

### TransitionRequest

`{ "to_status": "APPROVED", "reason": "optional, required for REJECTED", "approved_amount": "optional decimal, APPROVED only" }`

### FraudReviewRequest

`{ "outcome": "CLEARED" | "CONFIRMED_FRAUD", "notes": "3–1000 chars" }`

## Endpoints

| Method & path | Roles | Success | Errors |
|---|---|---|---|
| `GET /health` | public | 200 | |
| `POST /api/v1/claims` | CUSTOMER | 201 Claim, `Location`, event `claim.submitted` | 401, 403, 409 `DUPLICATE_CLAIM`, 422 (`VALIDATION_ERROR`, `POLICY_NOT_FOUND`, `POLICY_NOT_ACTIVE`, `INCIDENT_OUTSIDE_COVER`, `INCIDENT_IN_FUTURE`, `FIR_REQUIRED`, `AMOUNT_EXCEEDS_COVER`, `LATE_REPORTING`, `COVERAGE_NOT_APPLICABLE`), 503 `POLICY_SERVICE_UNAVAILABLE` |
| `GET /api/v1/claims?status=` | any | 200 `{ "items": [Claim] }` newest first; customers: own only | 422 bad status |
| `GET /api/v1/claims/{claim_id}` | owner / staff | 200 Claim | 404 `CLAIM_NOT_FOUND` |
| `GET /api/v1/claims/{claim_id}/history` | owner / staff | 200 `{ "items": [StatusHistoryEntry] }` oldest first | 404 |
| `POST /api/v1/claims/{claim_id}/transition` | ADJUSTER / ADMIN | 200 Claim, event `claim.status_changed` | 403, 404, 422 (`INVALID_STATUS_TRANSITION`, `REASON_REQUIRED`, `FRAUD_ASSESSMENT_PENDING`, `FRAUD_REVIEW_REQUIRED`, `FIR_DOCUMENT_REQUIRED`, `INVALID_APPROVED_AMOUNT`) |
| `POST /api/v1/claims/{claim_id}/fraud-review` | ADJUSTER / ADMIN | 200 Claim (CONFIRMED_FRAUD also emits `claim.status_changed`) | 403, 404, 422 `FRAUD_REVIEW_NOT_PENDING` |

## Outbound call

`GET {POLICY_SERVICE_URL}/api/v1/policies/{policy_id}` with the caller's bearer token and
`X-Correlation-ID`; timeout `POLICY_SERVICE_TIMEOUT_SECONDS` (3). 404 → `POLICY_NOT_FOUND`;
timeout/connection error/5xx → `POLICY_SERVICE_UNAVAILABLE`.

## Events produced

| Event | data |
|---|---|
| claim.submitted | `claim_id, claim_number, customer_id, policy_id, vehicle_registration_number, claim_type, claimed_amount, incident_date, incident_time, witness_count, fir_provided, description, policy_term_start_date, idv` (the last two describe the term covering the incident; fraud-service needs them) |
| claim.status_changed | `claim_id, customer_id, from_status, to_status, actor_id, reason` |

## Events consumed (queue `claim-service.events`)

| Event | Effect |
|---|---|
| fraud.assessed `{claim_id, risk_score, risk_level, requires_review, category, severity, source}` | store assessment + classification; BR-FRD-01b |
| document.validated `{document_id, claim_id, document_type, is_valid, issues[]}` | upsert document reference (latest result wins per document_id) |

Consumer process: `python -m app.consumer` (requires `EVENT_BUS=rabbitmq`).
