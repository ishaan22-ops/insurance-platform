# policy-service: API Specification

Base URL `http://localhost:8002`, prefix `/api/v1`, JWT Bearer on every endpoint except `/health`.
Error envelope, correlation ID and unknown-field rejection as in customer-service
(`skill.md` §5). Money values are JSON **strings** with 2 decimals (e.g. `"7340.50"`) so no
precision is lost.

## Schemas

### Vehicle

| Field | Type | Rules |
|---|---|---|
| registration_number | string | BR-POL-13 (normalised in responses) |
| vehicle_type | enum | `PRIVATE_CAR`, `TWO_WHEELER` |
| make | string | 1–50 chars |
| model | string | 1–50 chars |
| manufacture_year | int | 1980–2100 at schema level; BR-POL-14 in service |
| engine_cc | int | 50–8000 |
| ex_showroom_price | decimal | 30000–10000000 |

### QuoteRequest / PurchaseRequest (same shape)

| Field | Type | Rules |
|---|---|---|
| vehicle | Vehicle | required |
| coverage_type | enum | `COMPREHENSIVE`, `THIRD_PARTY_ONLY` |
| claim_free_years | int | 0–50, default 0 |
| start_date | date \| null | BR-POL-05; default today (IST) |

### PremiumBreakdown

Example: new (age 0) 1197 cc car, ex-showroom ₹5,00,000, 1 claim-free year.

```json
{ "idv": "475000.00", "own_damage_premium": "15594.25", "ncb_percent": 20,
  "ncb_discount": "3118.85", "third_party_premium": "3416.00", "net_premium": "15891.40",
  "gst": "2860.45", "total_premium": "18751.85" }
```

### Quote (response)

`{ "coverage_type", "start_date", "end_date", "vehicle_age", "premium": PremiumBreakdown }`

### PolicyTerm

`{ "term_number": 1, "start_date": "2026-12-01", "end_date": "2027-11-30", "premium": PremiumBreakdown }`

### Policy (response)

```json
{
  "id": "uuid", "policy_number": "MOT-2026-482913", "customer_id": "uuid",
  "status": "ACTIVE", "coverage_type": "COMPREHENSIVE",
  "vehicle": { "registration_number": "MH12AB1234", "vehicle_type": "PRIVATE_CAR", "make": "Maruti",
               "model": "Baleno", "manufacture_year": 2024, "engine_cc": 1197, "ex_showroom_price": "700000.00" },
  "claim_free_years": 1,
  "start_date": "2026-12-01", "end_date": "2027-11-30",
  "idv": "560000.00", "premium": { "...": "current term PremiumBreakdown" },
  "terms": [ { "term_number": 1, "start_date": "...", "end_date": "...", "premium": {} } ],
  "cancelled_at": null, "cancellation_reason": null,
  "created_at": "...", "updated_at": "..."
}
```

`status` is the effective status (BR-POL-04). `start_date`/`end_date`/`idv`/`premium` describe the
latest term; `terms` lists all terms oldest first. Consumers checking coverage for an incident
date (claim-service) must check it falls inside **a** term.

### CancelRequest

`{ "reason": "Vehicle sold" }` (3–500 chars).

## Endpoints

| Method & path | Roles | Success | Errors |
|---|---|---|---|
| `GET /health` | public | 200 `{status, service}` | |
| `POST /api/v1/policies/quote` | CUSTOMER | 200 Quote | 401, 403 `FORBIDDEN`, 422 `VALIDATION_ERROR` / `INVALID_START_DATE` / `VEHICLE_AGE_NOT_INSURABLE` |
| `POST /api/v1/policies` | CUSTOMER | 201 Policy, `Location`, event `policy.purchased` | as quote + 409 `VEHICLE_ALREADY_INSURED` |
| `GET /api/v1/policies?status=&customer_id=` | any | 200 `{ "items": [Policy] }` newest first | 422 bad status |
| `GET /api/v1/policies/{policy_id}` | owner / staff | 200 Policy | 404 `POLICY_NOT_FOUND` |
| `POST /api/v1/policies/{policy_id}/cancel` | owner / ADMIN | 200 Policy (CANCELLED), event `policy.cancelled` | 404, 422 `POLICY_NOT_CANCELLABLE` |
| `POST /api/v1/policies/{policy_id}/renew` | owner (CUSTOMER) | 200 Policy with new term, event `policy.renewed` | 403, 404, 409 `VEHICLE_ALREADY_INSURED`, 422 `POLICY_CANCELLED_NOT_RENEWABLE` / `RENEWAL_WINDOW_CLOSED` / `VEHICLE_AGE_NOT_INSURABLE` |

List semantics: a CUSTOMER always gets only their own policies (`customer_id` param ignored).
Staff get all policies, optionally filtered by `customer_id`. `status` filters by effective status.

## Events produced

| Event | data |
|---|---|
| policy.purchased | `policy_id, customer_id, policy_number, start_date, end_date, premium` (total, string) |
| policy.cancelled | `policy_id, customer_id, reason` |
| policy.renewed | `policy_id, customer_id, term_number, new_start_date, new_end_date` |

## Events consumed

None.
