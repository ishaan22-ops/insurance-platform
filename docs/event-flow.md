# Event Flows

Exchange: `insurance.events` (topic, durable). Each consumer has its own
durable queue `<service>.<purpose>` bound by routing key. Dead letters go to
`insurance.events.dlq` after 3 failed attempts.

## 1. Customer registration

```mermaid
sequenceDiagram
    actor U as Customer
    participant CS as customer-service
    participant MQ as RabbitMQ
    participant NS as notification-service
    U->>CS: POST /customers/register
    CS->>CS: validate, hash password, save
    CS-->>U: 201 Customer
    CS-)MQ: customer.registered
    MQ-)NS: customer.registered
    NS->>NS: create WELCOME notification
```

## 2. Policy purchase

```mermaid
sequenceDiagram
    actor U as Customer
    participant PS as policy-service
    participant MQ as RabbitMQ
    participant NS as notification-service
    U->>PS: POST /policies/quote
    PS-->>U: premium
    U->>PS: POST /policies
    PS->>PS: save ACTIVE policy
    PS-->>U: 201 Policy
    PS-)MQ: policy.purchased
    MQ-)NS: policy.purchased
```

## 3. Claim submission, fraud analysis, decision

```mermaid
sequenceDiagram
    actor U as Customer
    participant CL as claim-service
    participant PS as policy-service
    participant DS as document-service
    participant MQ as RabbitMQ
    participant FS as fraud-service
    participant NS as notification-service
    actor A as Adjuster

    U->>CL: POST /claims
    CL->>PS: GET /policies/{id}
    PS-->>CL: status ACTIVE, owner, coverage
    CL->>CL: rules (active policy, incident in period, FIR above 50,000)
    CL-->>U: 201 Claim SUBMITTED
    CL-)MQ: claim.submitted
    MQ-)FS: claim.submitted
    MQ-)NS: claim.submitted
    FS->>FS: classify + fraud score (rules + LLM)
    FS-)MQ: fraud.assessed
    MQ-)CL: fraud.assessed
    CL->>CL: store classification, set fraud_review_required
    U->>DS: POST /claims/{id}/documents
    DS->>DS: store file, validate document
    DS-)MQ: document.validated
    MQ-)CL: document.validated
    A->>CL: POST /claims/{id}/transition IN_REVIEW
    CL-)MQ: claim.status_changed
    A->>CL: POST /claims/{id}/transition APPROVED
    Note over CL: blocked while fraud review is required and not cleared
    CL-)MQ: claim.status_changed
    MQ-)NS: claim.status_changed
```

## Event envelope

```json
{
  "event_id": "uuid",
  "event_type": "claim.submitted",
  "version": 1,
  "occurred_at": "2026-12-01T10:00:00Z",
  "producer": "claim-service",
  "correlation_id": "uuid",
  "data": {}
}
```

## Event catalogue

| Event | data fields |
|---|---|
| customer.registered | customer_id, full_name |
| customer.updated | customer_id, changed_fields[] |
| policy.purchased | policy_id, customer_id, policy_number, start_date, end_date, premium |
| policy.cancelled | policy_id, customer_id, reason |
| policy.renewed | policy_id, customer_id, term_number, new_start_date, new_end_date |
| claim.submitted | claim_id, claim_number, customer_id, policy_id, vehicle_registration_number, claim_type, claimed_amount, incident_date, incident_time, witness_count, fir_provided, description, policy_term_start_date, idv |
| claim.status_changed | claim_id, customer_id, from_status, to_status, actor_id, reason |
| document.uploaded | document_id, claim_id, document_type |
| document.validated | document_id, claim_id, document_type, is_valid, issues[] |
| fraud.assessed | claim_id, customer_id, risk_score, risk_level, requires_review, category, severity, source |

**PII rule:** events carry IDs and names only, never email, phone, DOB,
address or licence numbers. Consumers that need contact details resolve them
from the owning service.

**Idempotency:** consumers record processed `event_id`s and ignore repeats.
