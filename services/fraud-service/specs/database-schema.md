# fraud-service: Database Schema

Database `fraud.db`, owned only by fraud-service.

## `claim_snapshots`

| Column | Type | Notes |
|---|---|---|
| claim_id | VARCHAR(36) PK | |
| customer_id | VARCHAR(36) INDEX | prior-claim counting |
| facts | JSON | claim.submitted payload |
| submitted_at | DATETIME | event `occurred_at` |
| duplicate_document_count | INTEGER | BR-FRS-05 |

## `assessments`

| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK autoincrement | |
| claim_id | VARCHAR(36) INDEX | |
| version | INTEGER | UNIQUE(claim_id, version) |
| risk_score | FLOAT | |
| risk_level | VARCHAR(10) | |
| requires_review | BOOLEAN | |
| indicators | JSON | [{code, evidence_field, detail}] |
| category, severity | VARCHAR(20) | |
| classification_confidence | FLOAT | |
| explanation | VARCHAR(2000) | |
| source, classification_source | VARCHAR(20) | |
| model | VARCHAR(50) NULL | |
| prompt_versions | JSON | |
| input_tokens, output_tokens | INTEGER | summed over both agents |
| cost_usd | FLOAT | |
| latency_ms | FLOAT | |
| trigger | VARCHAR(30) | |
| created_at | DATETIME | |

## `processed_events`

`event_id` VARCHAR(36) PK, `event_type`, `processed_at` (BR-FRS-01).

## `pending_claim_outcomes` (BR-FRS-13)

| Column | Type | Notes |
|---|---|---|
| claim_id | VARCHAR(36) PK | |
| outcome | VARCHAR(10) | `APPROVED` / `REJECTED` |
| occurred_at | DATETIME | event time; the latest wins |

## `narrative_index_events` (BR-FRS-12/13)

`event_id` VARCHAR(36) PK, `event_type`, `processed_at`. Separate from `processed_events` because the
index consumer receives the same `claim.submitted` events as the assessment consumer.

## `assessment_retrieval` (BR-FRS-16)

| Column | Type | Notes |
|---|---|---|
| assessment_id | INTEGER PK, FK assessments.id | |
| status | VARCHAR(12) | disabled / skipped / ok / empty / unavailable |
| vectorizer_version | VARCHAR(20) NULL | |
| candidate_count | INTEGER | |

## Narrative index (Azure Blob container `fraud-narratives`, ADR-015)

Not in `fraud.db`. One JSON blob per claim at `<vectorizer_version>/<claim_id>.json`:
`claim_id, vectorizer_version, narrative (sanitized), claim_type, outcome (APPROVED | REJECTED | null),
indices[], values[] (sparse L2-normalised vector), indexed_at, updated_at`. No customer id, raw
description, decision reason or contact data.
