# policy-service: Database Schema

Database `policy.db` (SQLite in dev), owned only by policy-service. Money columns use the shared
`Money` type: integer **paise** on disk, `Decimal` in code (exact on SQLite).

## Table `policies`

| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | VARCHAR(36) | PK | UUIDv4 |
| policy_number | VARCHAR(20) | NOT NULL, UNIQUE | BR-POL-10 |
| customer_id | VARCHAR(36) | NOT NULL, INDEX | soft reference to customer-service |
| status | VARCHAR(16) | NOT NULL | stored `ACTIVE` / `CANCELLED` only (BR-POL-04) |
| coverage_type | VARCHAR(20) | NOT NULL | |
| registration_number | VARCHAR(12) | NOT NULL, INDEX | normalised |
| vehicle_type | VARCHAR(16) | NOT NULL | |
| make | VARCHAR(50) | NOT NULL | |
| model | VARCHAR(50) | NOT NULL | |
| manufacture_year | INTEGER | NOT NULL | |
| engine_cc | INTEGER | NOT NULL | |
| ex_showroom_price | Money | NOT NULL | |
| claim_free_years | INTEGER | NOT NULL | |
| cancelled_at | DATETIME (tz) | NULL | |
| cancellation_reason | VARCHAR(500) | NULL | |
| created_at, updated_at | DATETIME (tz) | NOT NULL | UTC |

## Table `policy_terms`

| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | VARCHAR(36) | PK | |
| policy_id | VARCHAR(36) | FK → policies.id, NOT NULL | |
| term_number | INTEGER | NOT NULL; UNIQUE(policy_id, term_number) | 1, 2, … |
| start_date, end_date | DATE | NOT NULL | inclusive, IST |
| idv, own_damage_premium, ncb_discount, third_party_premium, net_premium, gst, total_premium | Money | NOT NULL | |
| ncb_percent | INTEGER | NOT NULL | |
| created_at | DATETIME (tz) | NOT NULL | |
