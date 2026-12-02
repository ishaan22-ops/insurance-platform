# document-service: Acceptance Criteria

| ID | Given | When | Then |
|---|---|---|---|
| AC-DOC-01 | my SUBMITTED claim | I upload a PDF FIR | 201 PENDING, file stored, `document.uploaded`; shortly after the document is VALID and `document.validated` is published |
| AC-DOC-02 | someone else's claim | I upload | 404 `CLAIM_NOT_FOUND` |
| AC-DOC-03 | a 0-byte file / an 11 MB file | I upload | 422 `FILE_EMPTY` / 413 `FILE_TOO_LARGE` |
| AC-DOC-04 | a `.pdf` named file that is actually an executable | I upload | 415 `UNSUPPORTED_FILE_TYPE` |
| AC-DOC-05 | a PDF declared as VEHICLE_PHOTO | I upload | 422 `INVALID_FILE_FOR_TYPE` |
| AC-DOC-06 | the same file twice on my claim | I upload again | 409 `DUPLICATE_DOCUMENT` |
| AC-DOC-07 | a file already attached to a different claim | I upload | 201 with `duplicate_count` 1; event carries it |
| AC-DOC-08 | an APPROVED / CLOSED claim | I upload | 422 `CLAIM_CLOSED_FOR_DOCUMENTS` |
| AC-DOC-09 | claim-service is down | I upload | 503 `CLAIM_SERVICE_UNAVAILABLE`, nothing stored |
| AC-DOC-10 | a repair estimate for another vehicle | validation runs | INVALID with `VEHICLE_MISMATCH` |
| AC-DOC-11 | a filename like `../../etc/passwd` | I upload | stored under a generated name; metadata keeps only `passwd` |
| AC-DOC-12 | my document | I download it | file bytes, attachment disposition, nosniff |
| AC-DOC-13 | another customer's document | I fetch / download | 404 |
| AC-DOC-14 | an adjuster | re-validates a document | validation re-runs and a new `document.validated` is published |
| AC-DOC-15 | LLM enabled but failing | validation runs | rules result used, `source = rules_fallback` |
