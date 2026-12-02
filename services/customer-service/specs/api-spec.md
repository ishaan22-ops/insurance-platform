# customer-service: API Specification

Base URL: `http://localhost:8001`. Version prefix: `/api/v1`. Content type: `application/json`.
Auth: `Authorization: Bearer <JWT>` unless marked public. All errors use the
shared envelope:

```json
{ "error": { "code": "STRING_CODE", "message": "Human readable", "correlation_id": "uuid", "details": [ { "field": "phone", "message": "..." } ] } }
```

`details` is present only for `VALIDATION_ERROR`. Every response carries `X-Correlation-ID`.
Request bodies reject unknown fields (`VALIDATION_ERROR`).

---

## Schemas

### Address

| Field | Type | Rules |
|---|---|---|
| line1 | string | 1–200 chars, required |
| line2 | string \| null | ≤ 200 chars |
| city | string | 1–100 chars, required |
| state | string | 1–100 chars, required |
| pincode | string | `^[1-9][0-9]{5}$` (BR-CUS-13) |

### CustomerRegistration (request)

| Field | Type | Rules |
|---|---|---|
| email | string | valid email, ≤ 254 chars |
| password | string | BR-CUS-03, checked by the service so 8–128 length failures return `WEAK_PASSWORD`; payloads > 1024 chars are rejected as `VALIDATION_ERROR` |
| full_name | string | 2–100 chars, trimmed |
| phone | string | BR-CUS-11 |
| date_of_birth | date `YYYY-MM-DD` | BR-CUS-02 |
| address | Address | required |
| driving_licence_number | string \| null | BR-CUS-12 |

### CustomerUpdate (request, all optional, at least one)

`full_name`, `phone`, `address` (full Address object replaces existing), `driving_licence_number`.
Any other field (e.g. `email`, `date_of_birth`, `role`) → `VALIDATION_ERROR` (BR-CUS-08).
`null` is accepted only for `driving_licence_number` (removes it); `null` for any other field → `VALIDATION_ERROR`.

### Customer (response)

```json
{
  "id": "0b6f3a2e-6a0b-4c1e-9d55-3d0f5a6e9a10",
  "email": "asha.rao@example.com",
  "full_name": "Asha Rao",
  "phone": "+919876543210",
  "date_of_birth": "1990-04-15",
  "address": { "line1": "12 MG Road", "line2": null, "city": "Pune", "state": "Maharashtra", "pincode": "411001" },
  "driving_licence_number": "MH1220150012345",
  "role": "CUSTOMER",
  "created_at": "2026-12-01T10:00:00Z",
  "updated_at": "2026-12-01T10:00:00Z"
}
```

Never contains password, hash, salt, lockout counters. For staff accounts `phone`, `date_of_birth` and `address` are `null`.

### LoginRequest / TokenResponse

```json
{ "email": "asha.rao@example.com", "password": "Secret123" }
```
```json
{ "access_token": "<jwt>", "token_type": "bearer", "expires_in": 1800, "role": "CUSTOMER" }
```

JWT claims: `sub` (account id), `role`, `iss`, `aud`, `iat`, `exp` (SEC-01).

---

## Endpoints

### GET /health (public)
`200` → `{ "status": "ok", "service": "customer-service" }`

### POST /api/v1/customers/register (public)
Body: CustomerRegistration.

| Status | When |
|---|---|
| 201 | Created → Customer; `Location: /api/v1/customers/{id}`; event `customer.registered` |
| 409 `EMAIL_ALREADY_REGISTERED` | BR-CUS-01 |
| 422 `AGE_REQUIREMENT_NOT_MET` | BR-CUS-02 |
| 422 `WEAK_PASSWORD` | BR-CUS-03 |
| 422 `VALIDATION_ERROR` | schema/format errors, unknown fields |

### POST /api/v1/auth/login (public)
Body: LoginRequest.

| Status | When |
|---|---|
| 200 | TokenResponse |
| 401 `INVALID_CREDENTIALS` | BR-CUS-06, BR-CUS-07 |
| 422 `VALIDATION_ERROR` | malformed body |

### GET /api/v1/customers/me (any authenticated role)

| Status | When |
|---|---|
| 200 | Customer for token `sub` |
| 401 `AUTHENTICATION_REQUIRED` / `INVALID_TOKEN` | no/invalid/expired token |
| 404 `CUSTOMER_NOT_FOUND` | account deleted after token issued |

### PATCH /api/v1/customers/me (any authenticated role)
Body: CustomerUpdate.

| Status | When |
|---|---|
| 200 | Updated Customer; event `customer.updated` |
| 401 | as above |
| 422 `NO_FIELDS_TO_UPDATE` | BR-CUS-09 (empty body, or every value equals current) |
| 422 `VALIDATION_ERROR` | BR-CUS-08, format errors |

### GET /api/v1/customers/{customer_id}

| Status | When |
|---|---|
| 200 | Customer: caller is the customer, or ADJUSTER/ADMIN/SYSTEM |
| 401 | no/invalid token |
| 404 `CUSTOMER_NOT_FOUND` | not found, or CUSTOMER requesting someone else (BR-CUS-10) |

---

## Events produced

| Event | Routing key | data |
|---|---|---|
| customer.registered | `customer.registered` | `{ "customer_id": "...", "full_name": "..." }` |
| customer.updated | `customer.updated` | `{ "customer_id": "...", "changed_fields": ["phone", "address"] }` |

## Events consumed
None.

## Operator CLI

```
python -m app.cli create-staff --email adj@insurer.in --full-name "A Adjuster" --role ADJUSTER
```
Password read from env `STAFF_PASSWORD` (never a CLI argument, so it doesn't land in shell history). Creates a staff account (BR-CUS-05).
