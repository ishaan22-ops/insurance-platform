# claim-service: Database Schema

Database `claim.db`, owned only by claim-service. Money via shared `Money` (paise).

## `claims`

| Column | Type | Notes |
|---|---|---|
| id | VARCHAR(36) PK | |
| claim_number | VARCHAR(20) UNIQUE | BR-CLM-10 |
| customer_id | VARCHAR(36) INDEX | |
| policy_id | VARCHAR(36) INDEX | soft reference |
| policy_number | VARCHAR(20) | snapshot for display |
| vehicle_registration_number | VARCHAR(12) | snapshot from policy (document validation) |
| policy_term_start_date | DATE | term covering the incident (fraud signal) |
| idv | Money | IDV of that term |
| claim_type | VARCHAR(20) | |
| incident_date | DATE | |
| incident_time | TIME NULL | |
| witness_count | INTEGER NULL | |
| incident_location | VARCHAR(200) | |
| description | VARCHAR(2000) | untrusted text (AI input) |
| claimed_amount | Money | |
| approved_amount | Money NULL | |
| fir_number | VARCHAR(50) NULL | |
| status | VARCHAR(16) | SUBMITTED / IN_REVIEW / APPROVED / REJECTED / CLOSED |
| fraud_review_status | VARCHAR(20) | NOT_REQUIRED / PENDING / CLEARED / CONFIRMED_FRAUD |
| fraud_assessed_at | DATETIME NULL | |
| fraud_risk_score | FLOAT NULL | 0–1 |
| fraud_risk_level | VARCHAR(10) NULL | |
| fraud_source | VARCHAR(20) NULL | `llm` / `rules_fallback` |
| category, severity | VARCHAR(20) NULL | classification |
| decision_reason | VARCHAR(1000) NULL | |
| fraud_review_notes | VARCHAR(1000) NULL | BR-FRD-01c |
| fraud_reviewed_by | VARCHAR(36) NULL | adjuster id |
| created_at, updated_at | DATETIME | UTC |

Index: (policy_id, incident_date, claim_type) for BR-CLM-08.

## `claim_status_history`

| Column | Type |
|---|---|
| id | INTEGER PK autoincrement | gives a total order even for same-timestamp entries |
| claim_id | FK → claims.id |
| from_status | VARCHAR(16) NULL |
| to_status | VARCHAR(16) |
| actor_id | VARCHAR(36) |
| actor_role | VARCHAR(16) |
| reason | VARCHAR(1000) NULL |
| created_at | DATETIME |

## `claim_documents`

| Column | Type | Notes |
|---|---|---|
| document_id | VARCHAR(36) PK | from document-service |
| claim_id | FK → claims.id | |
| document_type | VARCHAR(20) | |
| is_valid | BOOLEAN | |
| issues | JSON | list of issue codes |
| received_at | DATETIME | |

## `processed_events`

| Column | Type | Notes |
|---|---|---|
| event_id | VARCHAR(36) PK | idempotency (BR-CLM-16) |
| event_type | VARCHAR(50) | |
| processed_at | DATETIME | |
