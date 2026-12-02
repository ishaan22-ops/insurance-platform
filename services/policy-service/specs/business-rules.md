# policy-service: Business Rules

Traceability: FR-04, FR-05, FR-06 (skill.md §2); policy states and BR-POL-01..03 from
`context/insurance-domain.md`.

**Business date.** All policy dates are calendar dates in IST (UTC+05:30, no DST). "Today" means
the current IST date. A term covers `start_date` to `end_date` **inclusive**.

## Lifecycle and state

| ID | Rule | Error code (HTTP) |
|---|---|---|
| BR-POL-01 | A **CANCELLED** policy can never be renewed. | `POLICY_CANCELLED_NOT_RENEWABLE` (422) |
| BR-POL-02 | A vehicle (registration number) may have only one live policy: purchase is rejected if any non-cancelled policy for that registration has a latest term ending on/after the requested start date, regardless of owner. Same check applies when renewing an EXPIRED policy. | `VEHICLE_ALREADY_INSURED` (409) |
| BR-POL-03 | Each term is 12 months: `end_date = start_date + 1 year - 1 day` (a 29 Feb start ends 28 Feb). | n/a |
| BR-POL-04 | Effective status is computed on read: `CANCELLED` if cancelled; else `EXPIRED` if today > latest term `end_date`; else `ACTIVE`. Stored status is only `ACTIVE` or `CANCELLED`. | n/a |
| BR-POL-05 | `start_date` must be between today and today + 30 days; defaults to today. | `INVALID_START_DATE` (422) |
| BR-POL-06 | Renewal of an **ACTIVE** policy is allowed only within 30 days before the latest term's `end_date`; the new term starts the day after it (continuous cover). | `RENEWAL_WINDOW_CLOSED` (422) |
| BR-POL-07 | Renewal of an **EXPIRED** policy is allowed up to 90 days after `end_date` (grace); the new term starts today. Incidents in the gap are not covered. | `RENEWAL_WINDOW_CLOSED` (422) |
| BR-POL-08 | Renewal recalculates the premium using vehicle age at the new term start and the policy's NCB. | n/a |
| BR-POL-09 | Only an **ACTIVE** policy can be cancelled. A reason (3–500 chars) is required. Owner or ADMIN may cancel. | `POLICY_NOT_CANCELLABLE` (422) |
| BR-POL-10 | Policy number format `MOT-YYYY-NNNNNN`: year of issue + unique random 6-digit number. | n/a |

## Access

| ID | Rule | Error code (HTTP) |
|---|---|---|
| BR-POL-11 | Only `CUSTOMER` may quote, purchase and renew. | `FORBIDDEN` (403) |
| BR-POL-12 | Customers see and act on their own policies only; any other policy id returns 404. ADJUSTER, ADMIN and SYSTEM may read any policy. | `POLICY_NOT_FOUND` (404) |

## Vehicle

| ID | Rule | Error code (HTTP) |
|---|---|---|
| BR-POL-13 | Registration number normalised (upper case, spaces/hyphens removed) and must match `^[A-Z]{2}[0-9]{1,2}[A-Z]{0,3}[0-9]{4}$` or BH series `^[0-9]{2}BH[0-9]{4}[A-Z]{1,2}$`. | `VALIDATION_ERROR` (422) |
| BR-POL-14 | Vehicle age = term start year − manufacture year. Must be 0–15. | `VEHICLE_AGE_NOT_INSURABLE` (422) |
| BR-POL-15 | Ranges: `engine_cc` 50–8000; `ex_showroom_price` ₹30,000–₹1,00,00,000; `claim_free_years` 0–50. | `VALIDATION_ERROR` (422) |

## Premium calculation (BR-POL-16)

All money is `Decimal`, each component rounded to 2 dp, ROUND_HALF_UP.

**1. IDV** = `ex_showroom_price × (1 − depreciation)` for COMPREHENSIVE; `0` for THIRD_PARTY_ONLY.

| Vehicle age (years) | 0 | 1 | 2 | 3 | 4 | ≥ 5 |
|---|---|---|---|---|---|---|
| Depreciation | 5 % | 15 % | 20 % | 30 % | 40 % | 50 % |

**2. Own-damage (OD) basic** = `IDV × OD rate` (COMPREHENSIVE only; 0 otherwise).

| Vehicle type | engine_cc ≤ 1000 / ≤ 150 | ≤ 1500 / ≤ 350 | above |
|---|---|---|---|
| PRIVATE_CAR | 3.127 % | 3.283 % | 3.440 % |
| TWO_WHEELER (≤150 / ≤350 / above) | 1.708 % | 1.793 % | 1.879 % |

**3. NCB discount** = `OD basic × NCB %`, NCB from `claim_free_years`:

| Claim-free years | 0 | 1 | 2 | 3 | 4 | ≥ 5 |
|---|---|---|---|---|---|---|
| NCB | 0 % | 20 % | 25 % | 35 % | 45 % | 50 % |

**4. Third-party (TP) premium** (fixed, both coverage types):

| PRIVATE_CAR | ≤ 1000 cc ₹2,094 | ≤ 1500 cc ₹3,416 | above ₹7,897 |
|---|---|---|---|
| **TWO_WHEELER** | ≤ 75 cc ₹538 · ≤ 150 cc ₹714 · ≤ 350 cc ₹1,366 · above ₹2,804 | | |

**5.** `net = OD basic − NCB discount + TP`; `gst = net × 18 %`; `total = net + gst`.

These are the platform's product rates; changing them is a spec change.

## Events (BR-POL-17)

Published after commit, no PII (AR-06): `policy.purchased`, `policy.cancelled`, `policy.renewed`.
