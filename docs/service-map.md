# Service Map

| Service | Port | DB | Publishes | Consumes | Calls (sync) |
|---|---|---|---|---|---|
| customer-service | 8001 | customer.db | customer.registered, customer.updated | — | — |
| policy-service | 8002 | policy.db | policy.purchased, policy.cancelled, policy.renewed | — | — |
| claim-service | 8003 | claim.db | claim.submitted, claim.status_changed | document.validated, fraud.assessed | policy-service `GET /policies/{id}` |
| document-service | 8004 | document.db + files | document.uploaded, document.validated | — | claim-service `GET /claims/{id}`; customer-service `GET /customers/me`; LLM |
| fraud-service | 8005 | fraud.db + narrative blob container | fraud.assessed | claim.submitted, document.validated, claim.status_changed (index consumer) | LLM only (Claude API or Foundry) |
| notification-service | 8006 | notification.db | — | customer.registered, policy.*, claim.*, fraud.assessed | — |

## Responsibilities

**customer-service**: registration, credentials, login (token issuer), profile management.

**policy-service**: quotes and premium calculation, purchase, cancellation, renewal, expiry. Answers "is policy X active for customer Y on date D?".

**claim-service**: claim intake with business-rule validation (active policy, FIR above ₹50,000), lifecycle state machine, status history/audit, adjuster decisions. Blocks approval while fraud review is outstanding.

**document-service**: upload/download claim documents to local storage, type and size checks, checksum, runs the Document Validation Agent.

**fraud-service**: hosts the Claim Classification Agent and Fraud Detection Agent, stores assessments, decides whether fraud review is required.

**notification-service**: turns domain events into customer notifications (stored; email/SMS channels pluggable), exposes inbox API.

## Environment variables (common)

| Variable | Default (dev) | Purpose |
|---|---|---|
| `ENV` | `dev` | `dev` / `test` / `prod` |
| `DATABASE_URL` | `sqlite:///./<service>.db` | SQLAlchemy URL |
| `JWT_SECRET` | `dev-secret-change-me` | HS256 key (refused when `ENV=prod`) |
| `JWT_ISSUER` | `insurance-platform` | |
| `JWT_AUDIENCE` | `insurance-api` | |
| `EVENT_BUS` | `memory` | `memory` (single process/tests), `sqlite` (local multi-process), `rabbitmq` |
| `EVENT_STORE_PATH` | `./events.db` | shared event log when `EVENT_BUS=sqlite` |
| `RABBITMQ_URL` | `amqp://guest:guest@localhost:5672/` | |
| `LOG_LEVEL` | `INFO` | |

### claim-service specific

| Variable | Default | Purpose |
|---|---|---|
| `POLICY_SERVICE_URL` | `http://localhost:8002` | sync policy lookup |
| `POLICY_SERVICE_TIMEOUT_SECONDS` | `3.0` | capped at 3 s (AR-05) |
| `FRAUD_REVIEW_AMOUNT_THRESHOLD` | `100000` | BR-FRD-01 |
| `FRAUD_REVIEW_SCORE_THRESHOLD` | `0.70` | BR-FRD-01 |

### document-service specific

| Variable | Default | Purpose |
|---|---|---|
| `STORAGE_BACKEND` | `local` | `local` (STORAGE_ROOT) or `blob` (Azure Blob, Entra ID; ADR-016) |
| `STORAGE_ROOT` | `./storage` | file storage root when `STORAGE_BACKEND=local` |
| `AZURE_STORAGE_ACCOUNT_URL` | — | `https://<account>.blob.core.windows.net`; required for `blob` |
| `DOCUMENTS_CONTAINER` | `claim-documents` | private container for claim files (BR-DOC-11/18) |
| `AZURE_STORAGE_CONNECTION_STRING` | | secret; key or SAS alternative to Entra ID, overrides the account URL (ADR-017) |
| `MAX_UPLOAD_BYTES` | `10485760` | BR-DOC-05 |
| `MAX_DOCUMENTS_PER_CLAIM` | `20` | BR-DOC-10 |
| `CLAIM_SERVICE_URL` | `http://localhost:8003` | ownership check |
| `CUSTOMER_SERVICE_URL` | `http://localhost:8001` | name for validation |

### AI settings (document-service, fraud-service)

| Variable | Default | Purpose |
|---|---|---|
| `LLM_ENABLED` | `false` | rules only when false |
| `ANTHROPIC_API_KEY` | | SDK credential |
| `LLM_MODEL` | `claude-opus-5-5` | |
| `LLM_EFFORT` | `low` | classification-style tasks |
| `LLM_TIMEOUT_SECONDS` | `5` | NFR-02 |
| `LLM_INPUT_USD_PER_MTOK` / `LLM_OUTPUT_USD_PER_MTOK` | `4` / `20` | cost tracking |
| `LLM_PROVIDER` | `anthropic` | `foundry`: Claude on Microsoft Foundry (ADR-015); `foundry-openai`: OpenAI-compatible Foundry deployment such as `gpt-oss-20b` (ADR-017) |
| `ANTHROPIC_FOUNDRY_RESOURCE` | | Foundry resource name (`LLM_MODEL` is then the deployment name) |
| `FOUNDRY_TOKEN_SCOPE` | `https://cognitiveservices.azure.com/.default` | Entra ID token scope |
| `LLM_FALLBACK_MODEL` | | Foundry: deployment retried after a refusal |
| `LLM_BASE_URL` | | `foundry-openai`: any Foundry endpoint link; normalised to `https://<resource>/openai/v1/` |
| `LLM_API_KEY` | | `foundry-openai`: endpoint key (secret). Empty uses Entra ID |
| `LLM_RESPONSE_FORMAT` | `json_object` | `foundry-openai`: `json_object` or `json_schema` |

### fraud-service similar-claim retrieval (skill.md §12.1)

| Variable | Default | Purpose |
|---|---|---|
| `RAG_ENABLED` | `false` | narrative indexing and retrieval |
| `NARRATIVE_REUSE_MIN_SIMILARITY` | `0.85` | cosine threshold |
| `NARRATIVE_RETRIEVAL_TOP_K` | `5` | max candidates (≤ 5) |
| `NARRATIVE_STORE` | `local` | `local` or `blob` |
| `NARRATIVE_STORE_PATH` | `./narratives` | `local` store root |
| `AZURE_STORAGE_ACCOUNT_URL` | | `https://<account>.blob.core.windows.net` |
| `NARRATIVE_CONTAINER` | `fraud-narratives` | blob container |
| `AZURE_STORAGE_CONNECTION_STRING` | | secret; key or SAS alternative to Entra ID (ADR-017) |
| `NARRATIVE_CACHE_SECONDS` | `60` | retrieval reuses the loaded index this long |

Consumers: claim-service, fraud-service and notification-service each run a second process from the same image: `python -m app.consumer`. fraud-service also runs `python -m app.index_consumer` (queue `fraud-service.narrative-index`: claim.submitted, claim.status_changed), which acknowledges and ignores events unless `RAG_ENABLED=true`.
