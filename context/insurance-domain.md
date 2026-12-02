# Insurance Domain: Motor

## Claim lifecycle

```mermaid
stateDiagram-v2
    [*] --> SUBMITTED: customer submits
    SUBMITTED --> IN_REVIEW: adjuster picks up
    IN_REVIEW --> APPROVED: adjuster approves (rules pass)
    IN_REVIEW --> REJECTED: adjuster rejects (reason required)
    APPROVED --> CLOSED: settlement complete
    REJECTED --> CLOSED: appeal window over
    SUBMITTED --> REJECTED: auto/adjuster reject (e.g. invalid policy discovered)
    CLOSED --> [*]
```

| From | Allowed to | Guard |
|---|---|---|
| SUBMITTED | IN_REVIEW, REJECTED | actor is ADJUSTER |
| IN_REVIEW | APPROVED | fraud review not pending; FIR document present when amount > ₹50,000 |
| IN_REVIEW | REJECTED | reason required |
| APPROVED | CLOSED | — |
| REJECTED | CLOSED | — |
| CLOSED | (none) | terminal |

Any other transition is rejected with `INVALID_STATUS_TRANSITION`.
Every transition is written to claim status history (from, to, actor, reason, timestamp).

## Policy states

```mermaid
stateDiagram-v2
    [*] --> ACTIVE: purchased
    ACTIVE --> EXPIRED: end_date passed
    ACTIVE --> CANCELLED: customer/insurer cancels
    ACTIVE --> ACTIVE: renewed (period extended)
    EXPIRED --> ACTIVE: renewed (new period)
    CANCELLED --> [*]: terminal, cannot renew
```

| State | Can claim? | Can renew? | Can cancel? |
|---|---|---|---|
| ACTIVE | yes | yes (within 30 days of end) | yes |
| EXPIRED | no | yes (within 90 days grace) | no |
| CANCELLED | no | **no** (BR-POL-01) | no |

Expiry is evaluated on read: a policy stored as ACTIVE whose `end_date` is in
the past is reported and treated as EXPIRED.

## Business rules (canonical)

| ID | Rule | Enforced in |
|---|---|---|
| BR-CLM-01 | Claims require an ACTIVE policy owned by the claimant; incident date within policy period and not in the future | claim-service |
| BR-CLM-02 | Claimed amount > ₹50,000 requires FIR number at submission and FIR document before approval | claim-service, document-service |
| BR-CLM-03 | Claimed amount must be > 0 and ≤ policy IDV (Insured Declared Value) | claim-service |
| BR-CLM-04 | Claim must be reported within 30 days of the incident | claim-service |
| BR-CLM-05 | Rejection requires a reason | claim-service |
| BR-POL-01 | Policy cannot be renewed after cancellation | policy-service |
| BR-POL-02 | One ACTIVE policy per vehicle registration number | policy-service |
| BR-POL-03 | Policy term is 12 months | policy-service |
| BR-FRD-01 | Fraud review required above configurable amount threshold or risk score threshold; blocks approval until cleared | fraud-service, claim-service |
| BR-CUS-* | Customer rules | see `services/customer-service/specs/business-rules.md` |

## Claim types

`OWN_DAMAGE` (accident damage to own vehicle), `THEFT`, `FIRE`,
`NATURAL_CALAMITY` (flood, cyclone, earthquake), `THIRD_PARTY` (damage/injury
to others), `GLASS`.

## Document types

| Type | When required |
|---|---|
| `FIR` | amount > ₹50,000; always for THEFT |
| `VEHICLE_PHOTO` | OWN_DAMAGE, FIRE, NATURAL_CALAMITY, GLASS |
| `REPAIR_ESTIMATE` | OWN_DAMAGE, GLASS |
| `DRIVING_LICENCE` | OWN_DAMAGE, THIRD_PARTY |
| `RC_COPY` | always (vehicle registration certificate) |
| `OTHER` | optional |

## Common fraud indicators

- Claim filed very soon after policy start (< 15 days).
- Multiple claims by the same customer in a short window.
- Claimed amount close to IDV or just under review thresholds.
- Incident date at night with no witnesses/FIR for high amounts.
- Description inconsistent with claim type or documents.
- Duplicate documents (same checksum) across different claims.
- Late reporting (> 7 days) for theft.
