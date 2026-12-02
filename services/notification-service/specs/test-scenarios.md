# notification-service: Test Scenarios

Names `test_ns_tc_NN_<behaviour>`.

| ID | Scenario | Covers | Level |
|---|---|---|---|
| NS-TC-01 | Each customer event type renders the expected title/body and recipient | BR-NOT-02, AC-NOT-01..03 | U |
| NS-TC-02 | Rejection includes reason; approval does not | BR-NOT-05, AC-NOT-04 | U |
| NS-TC-03 | Claim number from claim refs; unknown claim → "your claim" | BR-NOT-04 | U |
| NS-TC-04 | fraud.assessed: review required → one ADJUSTERS alert per claim; not required → none | BR-NOT-03, AC-NOT-05 | U |
| NS-TC-05 | Duplicate event id → one notification; unknown event type ignored; malformed payload raises | BR-NOT-01, AC-NOT-06 | U |
| NS-TC-06 | List own, newest first, unread_only, limit bounds, unread_count | BR-NOT-07/09, AC-NOT-07 | I |
| NS-TC-07 | Mark read idempotent; other customer → 404 | BR-NOT-07/08, AC-NOT-07/08 | I |
| NS-TC-08 | Staff see ADJUSTERS queue; SYSTEM → 403 | BR-NOT-07 | I |
| NS-TC-09 | Notification text contains no email/phone even if extra fields are present in an event | BR-NOT-04 | U |
| NS-TC-10 | Health | api-spec | I, C |
