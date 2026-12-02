# customer-service: Acceptance Criteria

## Story: Registration (FR-01)
*As a prospective customer I want to register so that I can buy policies and file claims.*

| ID | Given | When | Then |
|---|---|---|---|
| AC-CUS-01 | a new email and valid details | I register | 201 with my profile (no password data), role CUSTOMER, `customer.registered` published |
| AC-CUS-02 | an email already registered (any letter case) | I register | 409 `EMAIL_ALREADY_REGISTERED` and no event |
| AC-CUS-03 | a date of birth giving age < 18 today | I register | 422 `AGE_REQUIREMENT_NOT_MET` |
| AC-CUS-04 | a password missing uppercase/lowercase/digit or < 8 chars | I register | 422 `WEAK_PASSWORD` |
| AC-CUS-05 | an invalid phone, pincode, licence or email | I register | 422 `VALIDATION_ERROR` naming the field |
| AC-CUS-06 | a body containing `role: ADMIN` | I register | 422 `VALIDATION_ERROR`; no account created |

## Story: Login (FR-02)

| ID | Given | When | Then |
|---|---|---|---|
| AC-CUS-07 | a registered account | I log in with correct credentials | 200 with a bearer JWT (30-min expiry) whose `sub` is my id |
| AC-CUS-08 | wrong password or unknown email | I log in | 401 `INVALID_CREDENTIALS`, identical message in both cases |
| AC-CUS-09 | 5 consecutive failed attempts | I log in with the correct password within 15 min | 401 `INVALID_CREDENTIALS` |
| AC-CUS-10 | a lock that started > 15 minutes ago | I log in correctly | 200 and the counter resets |

## Story: Profile management (FR-03)

| ID | Given | When | Then |
|---|---|---|---|
| AC-CUS-11 | a valid token | I GET /customers/me | 200 with my profile |
| AC-CUS-12 | no token, a tampered token or an expired token | I call a protected endpoint | 401 |
| AC-CUS-13 | a valid token | I PATCH phone and address | 200 with updated values (phone normalised), `customer.updated` lists `["phone","address"]` |
| AC-CUS-14 | a valid token | I PATCH `email` or `date_of_birth` | 422 `VALIDATION_ERROR`, nothing changes |
| AC-CUS-15 | a valid token | I PATCH with `{}` or unchanged values | 422 `NO_FIELDS_TO_UPDATE` |
| AC-CUS-16 | I am a CUSTOMER | I GET another customer's id | 404 `CUSTOMER_NOT_FOUND` |
| AC-CUS-17 | I am an ADJUSTER | I GET any customer's id | 200 |

## Story: Observability & security (NFR-05, SEC-08)

| ID | Given | When | Then |
|---|---|---|---|
| AC-CUS-18 | any request with `X-Correlation-ID: abc-123` | it completes | response echoes `X-Correlation-ID: abc-123` |
| AC-CUS-19 | registration and login | logs are emitted | no log line contains the password or full email |
