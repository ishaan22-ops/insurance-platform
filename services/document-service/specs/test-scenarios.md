# document-service: Test Scenarios

Names `test_ds_tc_NN_<behaviour>`. Agent scenarios also run through the AI eval harness
(`tests/ai-evals`, dataset `document-validation`).

| ID | Scenario | Covers | Level |
|---|---|---|---|
| DS-TC-01 | Upload PDF → 201 PENDING, stored on disk at generated path, uploaded event, then VALID + validated event | AC-DOC-01, BR-DOC-11/12/15 | I |
| DS-TC-02 | Foreign/unknown claim → 404; claim-service down → 503 and nothing stored | BR-DOC-01/02, AC-DOC-02/09 | U, I |
| DS-TC-03 | Empty file → `FILE_EMPTY`; over limit → 413 | BR-DOC-05, AC-DOC-03 | I |
| DS-TC-04 | Magic-byte detection: jpeg/png/pdf accepted; exe/text/zip rejected 415 regardless of name and header | BR-DOC-06, AC-DOC-04 | U, I |
| DS-TC-05 | PDF as VEHICLE_PHOTO → `INVALID_FILE_FOR_TYPE` | BR-DOC-07, AC-DOC-05 | I |
| DS-TC-06 | Same file twice on a claim → 409 | BR-DOC-08, AC-DOC-06 | I |
| DS-TC-07 | Same file on another claim → duplicate_count 1 in response and event | BR-DOC-09, AC-DOC-07 | I |
| DS-TC-08 | Closed/approved claim → `CLAIM_CLOSED_FOR_DOCUMENTS` | BR-DOC-03, AC-DOC-08 | I |
| DS-TC-09 | 21st document → `DOCUMENT_LIMIT_REACHED` | BR-DOC-10 | I |
| DS-TC-10 | Filename sanitisation (traversal, control chars, length) | BR-DOC-11, AC-DOC-11 | U |
| DS-TC-11 | Download: bytes, content type, attachment, nosniff; other customer 404; staff 200 | BR-DOC-16/17, AC-DOC-12/13 | I |
| DS-TC-12 | Staff list/revalidate; customer revalidate → 403 | BR-DOC-16, AC-DOC-14 | I |
| DS-TC-13 | Agent rules: type detection, TYPE_MISMATCH, VEHICLE_MISMATCH, EXPIRED, DATE_INCONSISTENT, NAME_MISMATCH, UNREADABLE, photo without text valid | BR-DOC-14, AC-DOC-10 | U |
| DS-TC-14 | Agent: injected instructions in document text are ignored and the document is judged on the rest | SEC-10 | U |
| DS-TC-15 | Agent hybrid: LLM adds issues, cannot remove rule issues, out-of-vocabulary output rejected → rules_fallback; LLM failure → rules_fallback | AR-14, AC-DOC-15 | U |
| DS-TC-16 | Validator crash → status ERROR, no event | BR-DOC-12 | U |
| DS-TC-17 | PDF text extraction (text PDF, corrupt PDF → empty) | BR-DOC-13 | U |
| DS-TC-18 | Customer name lookup failure skips name check, upload still succeeds | api-spec | U |
| DS-TC-19 | Health | api-spec | I, C |
| DS-TC-20 | Blob storage: save/read/delete by generated key, content type set, no overwrite, invalid keys refused | BR-DOC-11 | U |
| DS-TC-21 | Storage outage: upload 503 with no row kept, download 503, validation ERROR | BR-DOC-18 | U, I |
| DS-TC-22 | Migration copies local files to blob with checksum check, skips existing, reports mismatches | BR-DOC-19 | U |
| DS-TC-23 | Text-only model: file blocks never sent; scan with no extracted text keeps rules result with `model_cannot_read_files`; PDF with text is refined | BR-DOC-13, ADR-017 | U |
