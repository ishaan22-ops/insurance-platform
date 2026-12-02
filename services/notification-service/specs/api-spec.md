# notification-service: API Specification

Base URL `http://localhost:8006`, prefix `/api/v1`, JWT Bearer except `/health`.

## Notification (response)

```json
{
  "id": "uuid", "category": "claim.status_changed",
  "title": "Claim CLM-2026-104233 approved",
  "body": "Your claim CLM-2026-104233 has been approved.",
  "reference_type": "claim", "reference_id": "uuid",
  "channel": "IN_APP", "read": false, "read_at": null, "created_at": "2026-12-01T10:00:00Z"
}
```

## Endpoints

| Method & path | Roles | Success | Errors |
|---|---|---|---|
| `GET /health` | public | 200 | |
| `GET /api/v1/notifications?unread_only=false&limit=50` | CUSTOMER (own) / ADJUSTER, ADMIN (staff queue) | 200 `{ "items": [Notification], "unread_count": 3 }` | 403 (SYSTEM), 422 |
| `POST /api/v1/notifications/{notification_id}/read` | recipient | 200 Notification | 404 `NOTIFICATION_NOT_FOUND` |

## Events consumed (queue `notification-service.events`)

`customer.registered`, `policy.purchased`, `policy.cancelled`, `policy.renewed`,
`claim.submitted`, `claim.status_changed`, `fraud.assessed`.

## Events produced

None (`notification.sent` is reserved for external channels).

Consumer process: `python -m app.consumer`.
