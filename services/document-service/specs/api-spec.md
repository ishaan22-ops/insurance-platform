# document-service: API Specification

Base URL `http://localhost:8004`, prefix `/api/v1`, JWT Bearer except `/health`. Shared error
envelope and correlation ID.

## Document (response)

```json
{
  "id": "uuid", "claim_id": "uuid", "customer_id": "uuid",
  "document_type": "FIR", "original_filename": "fir-scan.pdf",
  "content_type": "application/pdf", "size_bytes": 182344, "sha256": "hex",
  "validation": {
    "status": "VALID", "detected_type": "FIR", "issues": [], "confidence": 0.9,
    "source": "rules", "validated_at": "2026-12-01T10:00:05Z"
  },
  "duplicate_count": 0,
  "uploaded_at": "2026-12-01T10:00:00Z"
}
```

`validation.status` ∈ `PENDING`, `VALID`, `INVALID`, `ERROR`. `source` ∈ `rules`, `llm`,
`rules_fallback` (LLM enabled but unavailable), or null while pending.

## Endpoints

| Method & path | Roles | Success | Errors |
|---|---|---|---|
| `GET /health` | public | 200 | |
| `POST /api/v1/claims/{claim_id}/documents` (multipart: `file`, `document_type`) | CUSTOMER (claim owner) | 201 Document (`PENDING`), `Location`, event `document.uploaded`; validation then runs and emits `document.validated` | 403, 404 `CLAIM_NOT_FOUND`, 409 `DUPLICATE_DOCUMENT`, 413 `FILE_TOO_LARGE`, 415 `UNSUPPORTED_FILE_TYPE`, 422 (`VALIDATION_ERROR`, `FILE_EMPTY`, `INVALID_FILE_FOR_TYPE`, `CLAIM_CLOSED_FOR_DOCUMENTS`, `DOCUMENT_LIMIT_REACHED`), 503 `CLAIM_SERVICE_UNAVAILABLE` |
| `GET /api/v1/claims/{claim_id}/documents` | owner / staff | 200 `{ "items": [Document] }` oldest first | |
| `GET /api/v1/documents/{document_id}` | owner / staff | 200 Document | 404 `DOCUMENT_NOT_FOUND` |
| `GET /api/v1/documents/{document_id}/content` | owner / staff | 200 file bytes, `Content-Disposition: attachment` | 404 |
| `POST /api/v1/documents/{document_id}/revalidate` | ADJUSTER / ADMIN | 200 Document (re-validated synchronously) + `document.validated` | 403, 404 |

## Outbound calls (timeout 3 s, caller's token forwarded)

| Call | Used for | Failure |
|---|---|---|
| claim-service `GET /api/v1/claims/{id}` | ownership, status, incident date, vehicle registration | 404 → `CLAIM_NOT_FOUND`; else `CLAIM_SERVICE_UNAVAILABLE` |
| customer-service `GET /api/v1/customers/me` | customer name for NAME_MISMATCH | any failure → name unknown, check skipped |

## Events produced

| Event | data |
|---|---|
| document.uploaded | `document_id, claim_id, document_type` |
| document.validated | `document_id, claim_id, document_type, is_valid, issues, detected_type, duplicate_count, source` |
