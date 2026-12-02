# document-service: Database Schema

Database `document.db`; files in the `claim-documents` Azure Blob container (`STORAGE_BACKEND=blob`) or under `STORAGE_ROOT` (`local`). Owned only by document-service.

## `documents`

| Column | Type | Notes |
|---|---|---|
| id | VARCHAR(36) PK | |
| claim_id | VARCHAR(36) INDEX | soft reference |
| customer_id | VARCHAR(36) INDEX | owner, from claim-service |
| document_type | VARCHAR(20) | declared |
| original_filename | VARCHAR(255) | sanitised, metadata only |
| content_type | VARCHAR(50) | detected from magic bytes |
| size_bytes | INTEGER | |
| sha256 | VARCHAR(64) INDEX | duplicate detection |
| storage_path | VARCHAR(500) | storage key `<claim_id>/<document_id>.<ext>`: blob name, or path relative to `STORAGE_ROOT` |
| claim_incident_date | DATE | validation context snapshot |
| claim_vehicle_registration | VARCHAR(12) | validation context snapshot |
| customer_name | VARCHAR(100) NULL | validation context snapshot |
| validation_status | VARCHAR(10) | PENDING / VALID / INVALID / ERROR |
| detected_type | VARCHAR(20) NULL | |
| issues | JSON | list of issue codes |
| confidence | FLOAT NULL | |
| validation_source | VARCHAR(20) NULL | rules / llm / rules_fallback |
| validation_explanation | VARCHAR(1000) NULL | |
| duplicate_count | INTEGER | BR-DOC-09 |
| uploaded_at | DATETIME | |
| validated_at | DATETIME NULL | |

Unique: (claim_id, sha256) — BR-DOC-08.
