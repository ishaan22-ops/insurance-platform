# customer-service: Test Scenarios

Test names follow `test_cs_tc_NN_<behaviour>` (skill.md §11).
Level: U = unit (service layer, fakes), I = integration (HTTP + SQLite), C = API contract.

| ID | Scenario | Covers | Level |
|---|---|---|---|
| CS-TC-01 | Register with valid data → 201, profile returned, no password fields | AC-CUS-01 | I, C |
| CS-TC-02 | Registration publishes `customer.registered` with only id + name | AC-CUS-01, BR-CUS-14 | U, I |
| CS-TC-03 | Duplicate email (different case) → 409 `EMAIL_ALREADY_REGISTERED`, no event | AC-CUS-02, BR-CUS-01 | U, I |
| CS-TC-04 | Age exactly 18 today → accepted (boundary) | BR-CUS-02 | U |
| CS-TC-05 | Age 18 minus one day → 422 `AGE_REQUIREMENT_NOT_MET` | AC-CUS-03, BR-CUS-02 | U, I |
| CS-TC-06 | DOB in future / > 100 years ago → `AGE_REQUIREMENT_NOT_MET` | BR-CUS-02 | U |
| CS-TC-07 | Weak passwords (each missing class; 7 chars; 129 chars) → `WEAK_PASSWORD` | AC-CUS-04, BR-CUS-03 | U |
| CS-TC-08 | Password stored hashed (pbkdf2, 600k), verify works, wrong fails | BR-CUS-04 | U |
| CS-TC-09 | Phone variants (`9876543210`, `+91 98765-43210`, `09876543210`) → `+919876543210`; invalid (`5876543210`, 9 digits) → 422 | BR-CUS-11 | U, I |
| CS-TC-10 | Invalid pincode / licence / email → 422 `VALIDATION_ERROR` with field | AC-CUS-05, BR-CUS-12/13 | I |
| CS-TC-11 | Extra field `role` on register → 422 | AC-CUS-06, BR-CUS-05 | I |
| CS-TC-12 | Login success → JWT with sub, role, iss, aud, exp (30 min) | AC-CUS-07 | U, I, C |
| CS-TC-13 | Wrong password and unknown email → identical 401 body (except correlation id) | AC-CUS-08, BR-CUS-06 | I |
| CS-TC-14 | 5 failures lock account; correct password then → 401 | AC-CUS-09, BR-CUS-07 | U |
| CS-TC-15 | Lock expired → login succeeds, counter reset | AC-CUS-10, BR-CUS-07 | U |
| CS-TC-16 | Successful login resets failed counter | BR-CUS-07 | U |
| CS-TC-17 | GET /me with valid token → 200 | AC-CUS-11 | I, C |
| CS-TC-18 | No token / tampered / expired / wrong audience → 401 | AC-CUS-12 | I |
| CS-TC-19 | PATCH phone + address → 200, normalised, event lists changed fields | AC-CUS-13, BR-CUS-14 | U, I |
| CS-TC-20 | PATCH email / date_of_birth → 422, unchanged | AC-CUS-14, BR-CUS-08 | I |
| CS-TC-21 | PATCH `{}` or same values → `NO_FIELDS_TO_UPDATE` | AC-CUS-15, BR-CUS-09 | U, I |
| CS-TC-22 | Customer GET other customer → 404 | AC-CUS-16, BR-CUS-10 | I |
| CS-TC-23 | Adjuster GET any customer → 200 | AC-CUS-17, BR-CUS-10 | I |
| CS-TC-24 | Correlation ID echoed; generated when absent; unsafe value replaced | AC-CUS-18 | I |
| CS-TC-25 | Logs contain no password/email during register + login | AC-CUS-19, SEC-08 | I |
| CS-TC-26 | Event publish failure does not fail registration (logged) | ADR-004 | U |
| CS-TC-27 | Health endpoint → 200 `{status, service}` | api-spec | I, C |
| CS-TC-28 | Deactivated account → 401 `INVALID_CREDENTIALS` | BR-CUS-06 | U |
| CS-TC-29 | CLI creates staff account with requested role | BR-CUS-05 | U |
| CS-TC-30 | Service refuses to start in prod with default JWT secret | SEC-07 | U |
