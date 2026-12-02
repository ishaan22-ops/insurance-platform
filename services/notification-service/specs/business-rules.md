# notification-service: Business Rules

Traceability: FR-13, FR-14 (skill.md §2); event catalogue in docs/event-flow.md.

| ID | Rule | Error code (HTTP) |
|---|---|---|
| BR-NOT-01 | Each consumed event creates at most one notification; redelivered events are ignored (idempotent on `event_id`). | n/a |
| BR-NOT-02 | Customer notifications: `customer.registered` (welcome), `policy.purchased`, `policy.cancelled`, `policy.renewed`, `claim.submitted`, `claim.status_changed`. | n/a |
| BR-NOT-03 | Staff notification: `fraud.assessed` with `requires_review = true` creates one alert in the shared `ADJUSTERS` queue per claim (later assessments of the same claim don't repeat it). Customers are never told about fraud scores. | n/a |
| BR-NOT-04 | Message text is built only from event data, which carries no contact PII (AR-06). Claim numbers come from a local claim reference table filled by `claim.submitted`; if unknown, the text says "your claim". | n/a |
| BR-NOT-05 | Rejection notifications include the adjuster's reason; other status changes do not. | n/a |
| BR-NOT-06 | Channel is in-app (stored, delivered on read). Email/SMS channels plug in behind the same model later; they would resolve contact details from customer-service at send time, never from events. | n/a |
| BR-NOT-07 | Customers see only their own notifications. ADJUSTER and ADMIN see the `ADJUSTERS` queue. Others' notification ids → 404. | `NOTIFICATION_NOT_FOUND` (404), `FORBIDDEN` (403) |
| BR-NOT-08 | Marking as read is idempotent; `read_at` keeps the first read time. | n/a |
| BR-NOT-09 | Lists are newest first, max 100 per request (`limit` 1–100, default 50), with an `unread_count` for the caller. | `VALIDATION_ERROR` (422) |
