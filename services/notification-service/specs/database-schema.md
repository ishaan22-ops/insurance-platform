# notification-service: Database Schema

Database `notification.db`, owned only by notification-service.

## `notifications`

| Column | Type | Notes |
|---|---|---|
| id | VARCHAR(36) PK | |
| recipient_id | VARCHAR(36) INDEX | customer id, or `ADJUSTERS` |
| category | VARCHAR(50) | source event type |
| title | VARCHAR(200) | |
| body | VARCHAR(1000) | |
| reference_type | VARCHAR(20) | customer / policy / claim |
| reference_id | VARCHAR(36) | |
| channel | VARCHAR(10) | IN_APP |
| source_event_id | VARCHAR(36) UNIQUE | BR-NOT-01 |
| read_at | DATETIME NULL | |
| created_at | DATETIME | |

## `claim_refs`

| Column | Type | Notes |
|---|---|---|
| claim_id | VARCHAR(36) PK | |
| claim_number | VARCHAR(20) | from claim.submitted |
| fraud_alerted | BOOLEAN | BR-NOT-03 |

## `processed_events`

`event_id` PK, `event_type`, `processed_at` — includes events that produce no notification.
