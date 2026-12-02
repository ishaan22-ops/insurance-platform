# customer-service: Database Schema

Database: `customer.db` (SQLite, `DATABASE_URL`). Owned exclusively by customer-service (AR-02).

## Table `customers`

| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | VARCHAR(36) | PK | UUIDv4 |
| email | VARCHAR(254) | NOT NULL, UNIQUE | lower-cased (BR-CUS-01) |
| password_hash | VARCHAR(255) | NOT NULL | `pbkdf2_sha256$<iterations>$<salt_b64>$<hash_b64>` (BR-CUS-04) |
| full_name | VARCHAR(100) | NOT NULL | |
| phone | VARCHAR(13) | NULL* | E.164 `+91XXXXXXXXXX` |
| date_of_birth | DATE | NULL* | immutable |
| address_line1 | VARCHAR(200) | NULL* | |
| address_line2 | VARCHAR(200) | NULL | |
| city | VARCHAR(100) | NULL* | |
| state | VARCHAR(100) | NULL* | |
| pincode | VARCHAR(6) | NULL* | |
| driving_licence_number | VARCHAR(15) | NULL | normalised |
| role | VARCHAR(16) | NOT NULL, default `CUSTOMER` | CUSTOMER / ADJUSTER / ADMIN |
| is_active | BOOLEAN | NOT NULL, default true | deactivated accounts cannot log in |
| failed_login_attempts | INTEGER | NOT NULL, default 0 | BR-CUS-07 |
| locked_until | DATETIME (tz) | NULL | BR-CUS-07 |
| created_at | DATETIME (tz) | NOT NULL | UTC |
| updated_at | DATETIME (tz) | NOT NULL | UTC |

Indexes: `ux_customers_email` (unique on email).

Staff accounts share this table, distinguished by `role` (BR-CUS-05).

\* NULL is allowed at the database level only for staff accounts created by the CLI, which carry no personal profile. For `CUSTOMER` accounts these fields are mandatory and enforced by the registration API.
Schema is created via `Base.metadata.create_all` in dev; Alembic before shared environments.
