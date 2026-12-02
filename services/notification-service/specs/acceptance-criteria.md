# notification-service: Acceptance Criteria

| ID | Given | When | Then |
|---|---|---|---|
| AC-NOT-01 | I just registered | `customer.registered` is consumed | I have a welcome notification |
| AC-NOT-02 | I bought / cancelled / renewed a policy | the event is consumed | a notification with the policy number or dates |
| AC-NOT-03 | my claim was submitted and later approved | the events are consumed | "received" then "approved" notifications naming the claim number |
| AC-NOT-04 | my claim was rejected | `claim.status_changed` is consumed | the notification includes the reason |
| AC-NOT-05 | a claim needs fraud review | `fraud.assessed` (requires_review) is consumed twice for the claim | one alert in the adjusters' queue; the customer gets nothing |
| AC-NOT-06 | the same event delivered twice | consumed | one notification |
| AC-NOT-07 | I have notifications | I list unread only / mark one read | correct items, unread count drops, read is idempotent |
| AC-NOT-08 | another customer's notification id | I mark it read | 404 |
