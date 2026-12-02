# customer-service: Business Rules

Traceability: FR-01, FR-02, FR-03 (skill.md §2); SEC-04, SEC-05, SEC-08 (skill.md §8).

| ID | Rule | Error code (HTTP) |
|---|---|---|
| BR-CUS-01 | Email is unique across all accounts, compared case-insensitively; stored lower-cased and trimmed. | `EMAIL_ALREADY_REGISTERED` (409) |
| BR-CUS-02 | Customer must be at least **18** years old on the registration date (policyholder must be an adult). Date of birth cannot be in the future or more than 100 years ago. | `AGE_REQUIREMENT_NOT_MET` (422) |
| BR-CUS-03 | Password: 8–128 characters, at least one uppercase letter, one lowercase letter and one digit. | `WEAK_PASSWORD` (422) |
| BR-CUS-04 | Passwords stored only as PBKDF2-HMAC-SHA256 hash, 600 000 iterations (the service refuses to start in `prod` with fewer; tests may lower it for speed), 16-byte random salt. Plaintext is never stored, returned or logged. | n/a |
| BR-CUS-05 | Public registration always creates role `CUSTOMER`. Staff accounts (`ADJUSTER`, `ADMIN`) are created only through the operator CLI. | n/a |
| BR-CUS-06 | Login with unknown email, wrong password, deactivated account or locked account all return the same generic error (no account enumeration). | `INVALID_CREDENTIALS` (401) |
| BR-CUS-07 | After **5** consecutive failed logins the account is locked for **15 minutes**. A successful login resets the counter. | `INVALID_CREDENTIALS` (401) |
| BR-CUS-08 | Email and date of birth are immutable after registration (identity attributes). Only `full_name`, `phone`, `address`, `driving_licence_number` are updatable. | `VALIDATION_ERROR` (422) |
| BR-CUS-09 | A profile update must change at least one field. | `NO_FIELDS_TO_UPDATE` (422) |
| BR-CUS-10 | A customer may read only their own profile. ADJUSTER and ADMIN may read any profile. A customer requesting another customer's profile gets 404 (SEC-03). | `CUSTOMER_NOT_FOUND` (404) |
| BR-CUS-11 | Phone numbers are Indian mobiles: 10 digits starting 6–9, optional `+91`/`0` prefix, spaces/hyphens ignored; stored as E.164 `+91XXXXXXXXXX`. | `VALIDATION_ERROR` (422) |
| BR-CUS-12 | Driving licence number (optional) is normalised to upper case with spaces/hyphens removed and must match `^[A-Z]{2}[0-9]{13}$` (state code + 13 digits). | `VALIDATION_ERROR` (422) |
| BR-CUS-13 | Pincode is 6 digits, first digit 1–9. | `VALIDATION_ERROR` (422) |
| BR-CUS-14 | Events `customer.registered` and `customer.updated` are published after commit and contain no PII except `full_name` (AR-06). Updated event lists changed field *names* only. | n/a |
