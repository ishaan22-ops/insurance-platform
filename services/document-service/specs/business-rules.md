# document-service: Business Rules

Traceability: FR-08, FR-12 (skill.md §2); document types from `context/insurance-domain.md`;
storage and upload security from skill.md §7 and SEC-09/SEC-10.

## Upload

| ID | Rule | Error code (HTTP) |
|---|---|---|
| BR-DOC-01 | The claim must exist and belong to the uploader: checked by calling claim-service with the caller's token (404 there → 404 here). Only CUSTOMER may upload. | `CLAIM_NOT_FOUND` (404), `FORBIDDEN` (403) |
| BR-DOC-02 | If claim-service is unreachable within 3 s or returns 5xx, the upload is refused. | `CLAIM_SERVICE_UNAVAILABLE` (503) |
| BR-DOC-03 | Documents can only be added while the claim is SUBMITTED or IN_REVIEW. | `CLAIM_CLOSED_FOR_DOCUMENTS` (422) |
| BR-DOC-04 | `document_type` ∈ FIR, VEHICLE_PHOTO, REPAIR_ESTIMATE, DRIVING_LICENCE, RC_COPY, OTHER. | `VALIDATION_ERROR` (422) |
| BR-DOC-05 | File size 1 byte – 10 MB (`MAX_UPLOAD_BYTES`). | `FILE_EMPTY` (422), `FILE_TOO_LARGE` (413) |
| BR-DOC-06 | File type is detected from magic bytes, never trusted from the header or extension; only JPEG, PNG and PDF are accepted. | `UNSUPPORTED_FILE_TYPE` (415) |
| BR-DOC-07 | VEHICLE_PHOTO must be an image (JPEG/PNG). | `INVALID_FILE_FOR_TYPE` (422) |
| BR-DOC-08 | The same file (SHA-256) cannot be uploaded twice to one claim. | `DUPLICATE_DOCUMENT` (409) |
| BR-DOC-09 | When the same file exists on *other* claims, the count is stored as `duplicate_count` and published (fraud signal DUPLICATE_DOCUMENT). The upload is still accepted. | n/a |
| BR-DOC-10 | At most 20 documents per claim. | `DOCUMENT_LIMIT_REACHED` (422) |
| BR-DOC-11 | Files are stored under the generated key `<claim_id>/<document_id>.<ext>`: in the private Azure Blob container `DOCUMENTS_CONTAINER` when `STORAGE_BACKEND=blob` (ADR-016), or under `STORAGE_ROOT` when `local`. Keys never come from the client; the client filename is kept as metadata only, reduced to its base name, control characters removed, max 255 chars. | n/a |
| BR-DOC-18 | If file storage is unreachable, an upload fails with 503 `STORAGE_UNAVAILABLE` and no document row is kept; a download fails with 503; validation records `ERROR` and can be re-run. An existing blob is never overwritten. | `STORAGE_UNAVAILABLE` (503) |
| BR-DOC-19 | `python -m app.cli migrate-files-to-blob` copies every stored document from `STORAGE_ROOT` into the blob container under the same key, verifies the SHA-256 recorded at upload, and skips keys already present. Idempotent; local files are not deleted. | n/a |

## Validation (Document Validation Agent)

| ID | Rule |
|---|---|
| BR-DOC-12 | Validation runs after the upload response (background); status `PENDING` → `VALID` / `INVALID`. If the validator itself crashes, status `ERROR` and no event; staff can re-run it. |
| BR-DOC-13 | Validation input: declared type, detected MIME type, text extracted from PDFs (≤ 20 pages, ≤ 20,000 chars), and claim context (vehicle registration, incident date, customer name when customer-service returns it). Images and PDFs are also sent to the LLM when AI is enabled and the model reads files. A text-only model (ADR-017) gets the text alone; when no text was extracted, the rules result stands (`fallback_reason = model_cannot_read_files`). |
| BR-DOC-14 | A document is valid only when the agent reports no issues. Issue codes: TYPE_MISMATCH, UNREADABLE, EXPIRED, MISSING_FIELDS, NAME_MISMATCH, VEHICLE_MISMATCH, DATE_INCONSISTENT, SUSPECTED_TAMPERING. |
| BR-DOC-15 | On completion, `document.validated` is published (claim-service uses it for the FIR approval gate; fraud-service for duplicates). |

## Access

| ID | Rule | Error code (HTTP) |
|---|---|---|
| BR-DOC-16 | Customers read only their own documents (404 otherwise). ADJUSTER, ADMIN and SYSTEM read any. Re-validation is ADJUSTER/ADMIN only. | `DOCUMENT_NOT_FOUND` (404), `FORBIDDEN` (403) |
| BR-DOC-17 | Downloads are sent as attachments with the detected content type and `X-Content-Type-Options: nosniff`. | n/a |
