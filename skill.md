# skill.md — Motor Insurance Claims Management Platform

> The master specification for the platform. Every agent, spec and line of code
> derives from this file. If code and this file disagree, this file wins until
> it is changed through a reviewed spec update.

Development flow (SDD):
**Specification → Architecture → Context → Agents → Implementation → Testing → Evaluation → Deployment**

---

## 1. Business Overview

A digital platform for a motor insurer that lets retail customers buy motor
policies and manage the full claim journey online: register, buy a policy,
submit a claim after an accident/theft, upload evidence, track status and get
notified. Internally, claims adjusters review claims, supported by AI
components that classify claims, score fraud risk and validate documents.

Currency is INR (₹). Jurisdiction is India (FIR = First Information Report filed
with police).

Actors:

| Actor | Description |
|---|---|
| CUSTOMER | Policyholder using the self-service API |
| ADJUSTER | Insurer staff who review and decide claims |
| ADMIN | Platform operator; manages users and configuration |
| SYSTEM | Internal services acting on events (no human) |

---

## 2. Functional Requirements

| ID | Requirement | Owner service |
|---|---|---|
| FR-01 | Customer can register with email + password and a KYC-lite profile | customer-service |
| FR-02 | Customer can log in and receive a JWT access token | customer-service |
| FR-03 | Customer can view and update own profile | customer-service |
| FR-04 | Customer can get a quote and purchase a motor policy for a vehicle | policy-service |
| FR-05 | Customer can list own policies and view active ones | policy-service |
| FR-06 | Customer can cancel a policy; can renew an ACTIVE/EXPIRED policy | policy-service |
| FR-07 | Customer can submit a claim against an ACTIVE policy | claim-service |
| FR-08 | Customer can upload claim documents (photos, FIR, estimates, licence) | document-service |
| FR-09 | Customer can track claim status and history | claim-service |
| FR-10 | Adjuster can move a claim through its lifecycle | claim-service |
| FR-11 | Every claim is classified and fraud-scored automatically | fraud-service |
| FR-12 | Uploaded documents are validated automatically | document-service |
| FR-13 | Customers are notified on registration, purchase, claim status changes | notification-service |
| FR-14 | Customer can list own notifications | notification-service |

---

## 3. Non-Functional Requirements

| ID | Category | Requirement |
|---|---|---|
| NFR-01 | Performance | p95 latency < 300 ms for synchronous CRUD endpoints (local, excluding AI calls) |
| NFR-02 | Performance | AI agent calls p95 < 5 s; always time-boxed with fallback |
| NFR-03 | Availability | A service failure must not cascade; events are retried, sync calls time out (≤ 3 s) |
| NFR-04 | Deployability | Each service has its own Dockerfile, DB and config; deployable alone |
| NFR-05 | Observability | Structured JSON logs with correlation ID on every request and event |
| NFR-06 | Security | OWASP API Top-10 addressed; no secrets in code; PII never logged |
| NFR-07 | Quality | ≥ 85 % line coverage per service; all spec scenarios have a test |
| NFR-08 | Maintainability | Clean Architecture layering (api → service → repository → model) |
| NFR-09 | Auditability | Every claim status transition is persisted with actor and timestamp |
| NFR-10 | AI cost | Per-claim AI cost tracked in USD (tokens × configured price); budget ≤ $0.03 per claim across all agents |

---

## 4. Service Boundaries

| Service | Port | Owns (data) | Does NOT own |
|---|---|---|---|
| customer-service | 8001 | Customers, credentials, token issuance | Policies, claims |
| policy-service | 8002 | Policies, vehicles, premiums, policy state | Customer profile |
| claim-service | 8003 | Claims, status history, adjuster decisions | Documents (only references) |
| document-service | 8004 | Document metadata + files, validation results | Claim state |
| fraud-service | 8005 | Fraud assessments, claim classifications, AI agents | Claim decision |
| notification-service | 8006 | Notifications, delivery log | Business state |

Rules:
- A service never reads another service's database.
- Cross-service reads are synchronous REST with timeout; cross-service state
  changes propagate via events.
- IDs are UUIDv4 strings, globally unique, safe to pass between services.

---

## 5. API Contracts

All APIs: REST + JSON, versioned under `/api/v1`, JWT Bearer auth (except
register/login/health), errors in a uniform envelope:

```json
{ "error": { "code": "POLICY_NOT_ACTIVE", "message": "...", "correlation_id": "..." } }
```

Every service exposes `GET /health` → `{"status": "ok", "service": "<name>"}`.

| Service | Method | Path | Auth |
|---|---|---|---|
| customer | POST | /api/v1/customers/register | public |
| customer | POST | /api/v1/auth/login | public |
| customer | GET | /api/v1/customers/me | CUSTOMER |
| customer | PATCH | /api/v1/customers/me | CUSTOMER |
| customer | GET | /api/v1/customers/{customer_id} | self / ADJUSTER / ADMIN |
| policy | POST | /api/v1/policies/quote | CUSTOMER |
| policy | POST | /api/v1/policies | CUSTOMER |
| policy | GET | /api/v1/policies?status=&customer_id= | CUSTOMER (own) / staff (all) |
| policy | GET | /api/v1/policies/{policy_id} | owner / ADJUSTER / ADMIN / SYSTEM |
| policy | POST | /api/v1/policies/{policy_id}/cancel | owner / ADMIN |
| policy | POST | /api/v1/policies/{policy_id}/renew | owner |
| claim | POST | /api/v1/claims | CUSTOMER |
| claim | GET | /api/v1/claims | CUSTOMER (own) / ADJUSTER (all) |
| claim | GET | /api/v1/claims/{claim_id} | owner / ADJUSTER |
| claim | GET | /api/v1/claims/{claim_id}/history | owner / ADJUSTER |
| claim | POST | /api/v1/claims/{claim_id}/transition | ADJUSTER |
| document | POST | /api/v1/claims/{claim_id}/documents (multipart) | owner |
| document | GET | /api/v1/claims/{claim_id}/documents | owner / ADJUSTER |
| document | GET | /api/v1/documents/{document_id}/content | owner / ADJUSTER |
| fraud | POST | /api/v1/fraud/assess | ADJUSTER / SYSTEM |
| fraud | GET | /api/v1/fraud/assessments/{claim_id} | ADJUSTER |
| notification | GET | /api/v1/notifications | CUSTOMER (own) |
| notification | POST | /api/v1/notifications/{notification_id}/read | recipient |

Detailed contracts live in `services/<name>/specs/api-spec.md` and are the
source of truth for API-contract tests.

---

## 6. Database Strategy

- **Database-per-service.** Each service has its own SQLite file
  (`<service>.db`) in local dev, configured by `DATABASE_URL`. The ORM
  (SQLAlchemy 2.x) keeps a swap to PostgreSQL a config change.
- Schema is created on startup in dev (`create_all`); a migration tool
  (Alembic) is introduced before any shared environment.
- Money is `Decimal` in code (never float) and serialised as 2-dp JSON strings. It is
  persisted through the shared `Money` column type as integer **paise**, which is exact on
  SQLite (no native decimal) and portable to PostgreSQL.
- Timestamps are UTC, ISO-8601, timezone-aware.
- Every table has `id` (UUID string PK), `created_at`, `updated_at`.
- Soft references only across services (store `policy_id`, never a FK).

---

## 7. Document Storage Strategy

- Files stored on local disk under `STORAGE_ROOT/<claim_id>/<document_id>.<ext>`.
- Original filename is kept only as metadata; on-disk name is generated (no path traversal).
- Allowed types: `image/jpeg`, `image/png`, `application/pdf`; max 10 MB per file.
- Type is verified from magic bytes, not only the `Content-Type` header.
- SHA-256 checksum stored for integrity and duplicate detection.
- A `StorageBackend` interface isolates the disk so S3/Azure Blob can be swapped in.

---

## 8. Security Requirements

| ID | Requirement |
|---|---|
| SEC-01 | JWT (HS256 in dev, RS256 target) issued by customer-service; claims: `sub`, `role`, `iss`, `aud`, `iat`, `exp`; 30 min expiry |
| SEC-02 | Every service validates signature, `iss`, `aud`, `exp` locally; no token → 401, wrong role → 403 |
| SEC-03 | Object-level authorization: a customer only ever sees own resources (return 404 rather than 403 for others' resources to avoid enumeration) |
| SEC-04 | Passwords hashed with PBKDF2-HMAC-SHA256, ≥ 600 000 iterations, per-user salt; constant-time compare |
| SEC-05 | Login failures return a generic message; no user enumeration |
| SEC-06 | Input validated by Pydantic schemas with strict lengths/patterns; unknown fields rejected |
| SEC-07 | Secrets via environment variables only; service refuses to start with the default secret when `ENV=prod` |
| SEC-08 | PII (email, phone, DOB, licence, address) never written to logs; masked where needed |
| SEC-09 | File uploads: size limit, magic-byte type check, generated filenames |
| SEC-10 | AI prompts treat claim text and documents as untrusted data (prompt-injection defence); AI output is schema-validated |
| SEC-11 | Dependency and code scanning (pip-audit, bandit) in CI |

---

## 9. Event Flows

RabbitMQ topic exchange **`insurance.events`**. Routing key = event type.
Envelope:

```json
{
  "event_id": "uuid", "event_type": "claim.submitted", "version": 1,
  "occurred_at": "2026-12-01T10:00:00Z", "producer": "claim-service",
  "correlation_id": "uuid", "data": { }
}
```

| Event | Producer | Consumers |
|---|---|---|
| customer.registered | customer | notification |
| customer.updated | customer | — |
| policy.purchased | policy | notification |
| policy.cancelled | policy | notification |
| policy.renewed | policy | notification |
| claim.submitted | claim | fraud, notification |
| claim.status_changed | claim | notification |
| document.uploaded | document | — (validation runs in-process) |
| document.validated | document | claim |
| fraud.assessed | fraud | claim, notification (high risk only, to adjusters) |

Delivery: at-least-once. Consumers are idempotent on `event_id`. Failed
messages go to `insurance.events.dlq` after 3 attempts. For local development
and CI, `EVENT_BUS=sqlite` provides the same semantics over a shared SQLite file (ADR-011). Full sequence
diagrams: `docs/event-flow.md`.

---

## 10. Logging Standards

- JSON lines to stdout, one object per line.
- Mandatory fields: `timestamp`, `level`, `service`, `logger`, `message`, `correlation_id`.
- Optional: `event`, `customer_id`, `claim_id`, `policy_id`, `duration_ms`, `status_code`, `method`, `path`.
- `X-Correlation-ID` header is accepted or generated, returned in the response,
  and propagated in outgoing HTTP calls and event envelopes.
- Levels: `ERROR` = needs action; `WARNING` = recovered/unexpected; `INFO` = business events + request summary; `DEBUG` = off in prod.
- Errors logged with `logger.exception(...)` so the stack trace is kept.
- Never log: passwords, tokens, full email/phone, document contents, raw AI prompts containing PII.

---

## 11. Testing Standards

| Level | Location | Scope |
|---|---|---|
| Unit | `services/<s>/tests/unit` | Domain rules, service layer with fakes; no I/O |
| Integration | `services/<s>/tests/integration` | FastAPI TestClient + real SQLite (temp file) + in-memory event bus |
| API contract | `tests/api-contract` | Responses match `api-spec.md` shapes/status codes |
| Cross-service | `tests/integration` | Multi-service flows via in-memory bus |
| AI evals | `tests/ai-evals` | Accuracy, precision, latency, regression, hallucination, cost on labelled datasets |
| Performance | `tests/performance` | Latency budget checks (NFR-01) |

- Every scenario in `test-scenarios.md` maps to ≥ 1 test, named
  `test_<scenario_id>_<short_name>` (e.g. `test_cs_tc_01_register_success`).
- Tests are deterministic: no network, no real LLM in unit/integration tests.
- Pytest markers: `unit`, `integration`, `contract`, `aieval`, `perf`.

---

## 12. AI Components

Hosted inside **fraud-service** (classification, fraud) and
**document-service** (document validation). Each component is an *agent*
with a spec (`agent.md`), a versioned prompt (`prompt.md`), a labelled
dataset (`evaluation-dataset.json`) and harness tests.

| Component | Input | Output (schema-validated) |
|---|---|---|
| Claim Classification Agent | claim type, description, amount, incident data | `category` ∈ {COLLISION, THEFT, FIRE, NATURAL_CALAMITY, VANDALISM, THIRD_PARTY, GLASS, OTHER}, `severity` ∈ {LOW, MEDIUM, HIGH}, `confidence` |
| Fraud Detection Agent | claim + policy facts + history | `risk_score` 0–1, `risk_level` ∈ {LOW, MEDIUM, HIGH}, `indicators[]` (each must cite an input fact), `requires_review`; optional `NARRATIVE_REUSE` indicator backed by retrieved similarity evidence |
| Document Validation Agent | doc type, extracted text/metadata | `is_valid`, `detected_type`, `issues[]`, `confidence` |

Design rules:
- **Hybrid:** deterministic rules run first (always), LLM adds judgement. If the
  LLM is unavailable, times out, or returns invalid JSON, the rule-based
  result is used and `source="rules_fallback"` is recorded.
- LLM provider is behind an interface (`insurance_common.llm`); default model
  `claude-opus-5-5` at `low` effort with structured JSON output and server-side refusal
  fallback, configurable via `LLM_MODEL` / `LLM_EFFORT`. AI is off unless `LLM_ENABLED=true`.
  Tests use a deterministic fake provider.
- AI never makes the final claim decision; it recommends. Fraud review is
  forced when `amount > FRAUD_REVIEW_AMOUNT_THRESHOLD` or `risk_score ≥ FRAUD_REVIEW_SCORE_THRESHOLD`.
- Every call logs model, prompt version, latency, token usage and cost.

### 12.1 Similar-claim retrieval (fraud-service, opt-in)

**Purpose.** Give the Fraud Detection Agent bounded context about claims with
similar narratives, so it can identify repeated story templates. This is an
advisory signal only: a prior claim's approval or rejection is not proof of
fraud, does not set the current claim's outcome, and cannot override
deterministic rules or a human decision.

**Storage and model provider (ADR-015).** The narrative index lives in an
Azure Blob Storage container owned by fraud-service (`NARRATIVE_STORE=blob`;
`local` is a file-system store with the same layout for development, and tests
use an in-memory store). Operational state that must commit atomically with
event handling (`pending_claim_outcomes`, index idempotency markers, assessment
retrieval metadata) stays in `fraud.db`. LLM calls may be routed to Claude on
Microsoft Foundry (`LLM_PROVIDER=foundry`). Both Azure services authenticate
with Microsoft Entra ID through `DefaultAzureCredential`; no Azure keys or
connection strings are configured. Embeddings stay local (hashed n-grams), so
no claim text leaves the service for embedding.

#### Retrieval architecture

The flow below shows how claim events build the fraud-service-owned index and
how an assessment may consume retrieved context. `RAG_ENABLED` gates both
indexing and retrieval; turning it off preserves the existing assessment path.

![Similar-claim retrieval architecture](docs/similar-claim-retrieval-architecture.svg)

The Mermaid source is kept below for editors that support Mermaid rendering.

<details>
<summary>Mermaid source: retrieval architecture</summary>

```mermaid
flowchart LR
    ClaimService["claim-service"] -->|"claim.submitted"| EventBus["Event bus"]
    ClaimService -->|"claim.status_changed"| EventBus
    EventBus --> FraudConsumer["fraud-service consumer"]
    FraudConsumer --> Screen["Screen and redact narrative"]
    Screen --> Vectorizer["Local hashed n-gram vectorizer"]
    Vectorizer -->|"Versioned vector and sanitized text"| Index[("fraud.db narrative index")]
    FraudConsumer -->|"APPROVED or REJECTED only"| Index

    Assessment["Fraud assessment flow"] --> CurrentText["Screened current narrative"]
    CurrentText --> Retrieval["Top-five cosine retrieval"]
    Index --> Retrieval
    Retrieval -->|"Sanitized candidates without claim IDs"| Context["Untrusted similar_claims context"]
    Context --> Agent["Fraud Detection Agent"]
    Agent -->|"Advisory fraud.assessed"| ClaimService
    RagFlag["RAG_ENABLED false by default"] -.-> FraudConsumer
    RagFlag -.-> Retrieval
```
</details>

#### Event and assessment sequence

![Similar-claim retrieval event and assessment sequence](docs/similar-claim-retrieval-sequence.svg)

<details>
<summary>Mermaid source: event and assessment sequence</summary>

```mermaid
sequenceDiagram
    participant CS as claim-service
    participant Bus as Event bus
    participant Consumer as fraud-service consumer
    participant Store as fraud.db
    participant Agent as Fraud Detection Agent

    CS->>Bus: claim.submitted
    Bus->>Consumer: Deliver submission event
    Consumer->>Consumer: Screen and redact description
    Consumer->>Store: Upsert sanitized narrative and vector by claim_id

    CS->>Bus: claim.status_changed
    Bus->>Consumer: Deliver terminal status event
    Consumer->>Store: Store APPROVED or REJECTED label only

    Agent->>Agent: Run deterministic rules
    Agent->>Store: Retrieve top five above threshold, excluding current claim
    Store-->>Agent: Sanitized candidates, similarity, opaque references
    Agent->>Agent: Screen and wrap candidates as untrusted context
    Agent->>Agent: Validate indicator code, evidence, reference, and score
    Note over Agent: Retrieval disabled or unavailable means continue without similar claims
```
</details>

**Boundary and ownership**

- Retrieval, indexing, embeddings, decision labels and their storage belong
  exclusively to fraud-service: its `fraud.db` and its narrative blob
  container. Do not add a knowledge service, cross-service database or
  container access, or a customer/staff retrieval API for this feature.
- Indexing runs in a dedicated consumer process (`python -m
  app.index_consumer`, queue `fraud-service.narrative-index`) so a blob
  storage outage retries or dead-letters index work only and never delays
  fraud assessments.
- The fraud consumer processes `claim.submitted` to create/update the
  claim's narrative index entry. It processes `claim.status_changed` to attach
  `APPROVED` or `REJECTED` to that entry. Other statuses do not change the
  label. Do not retain `reason` for this feature.
- Consumer updates are idempotent by `event_id`; the index is upserted by
  `claim_id`. Handle status events arriving before the submission/index event
  with a fraud-service-owned `pending_claim_outcomes` table keyed by
  `claim_id`; transfer the latest terminal outcome into the index when the
  submission is indexed, then remove the pending row.
- Event work runs in the fraud consumer process (ADR-007), not in claim
  submission's synchronous path. Event/index failures follow the consumer's
  retry and dead-letter behavior; they never block claim submission.

**Index and retrieval**

- `RAG_ENABLED=false` by default. When disabled, skip vector generation,
  index writes, backfill, and retrieval; the existing rules/LLM behavior is
  unchanged. When enabled, historical `ClaimSnapshot` records may be
  backfilled from fraud-service's own database with an idempotent command.
  Backfilled claims have unknown outcomes unless their status events are
  explicitly replayed; do not infer a decision from claim state absent an
  authoritative `claim.status_changed` event.
- Use a versioned `EmbeddingClient` protocol with a deterministic fake for
  tests. Initial production implementation is a local, offline, fixed-size
  hashed word/character n-gram vectorizer with cosine similarity: it requires
  no outbound embedding API or model download and targets repeated wording
  and story templates. It is not semantic paraphrase search; do not claim
  synonyms or materially different wording are reliably matched. Revisit the
  embedding implementation only through a measured evaluation and an ADR.
- Store normalized vectors in the fraud-service-owned narrative index (one
  JSON blob per claim at `<vectorizer version>/<claim_id>.json`), keyed
  uniquely by `claim_id`, with the vectorizer version, sanitized
  narrative needed for prompt context, claim type, optional terminal outcome,
  and index/update timestamps. The existing claim snapshot remains the source
  for customer identity and submission time; do not copy customer IDs or raw
  event payloads into the index. Do not persist the original description,
  decision reason, names, contact details, registration/policy numbers, or
  other direct identifiers in index text or metadata.
- `pending_claim_outcomes` contains only `claim_id`, terminal status, and
  event time for the out-of-order case; it is not part of retrieval and is
  deleted once applied. When retrieval is disabled, discard/acknowledge
  outcome events without retaining feature-specific data. Thus, historical
  labels are available only for replayed events or status changes consumed
  after enabling retrieval.
- Before indexing or prompting, screen descriptions with
  `insurance_common.prompt_safety.screen()` and redact direct identifiers.
  Store and retrieve only this screened, redacted narrative. If a description
  cannot be safely sanitized, omit its text from the index/context and record
  a non-PII skip reason. Always screen and wrap retrieved narratives using
  `untrusted("similar_claims", ...)`; retrieved text is attacker-controlled.
- Query the nearest five entries, exclude the current claim, and compute
  cosine similarity against the current screened/redacted narrative. Include
  only candidates at or above `NARRATIVE_REUSE_MIN_SIMILARITY` (initial
  default `0.85`, constrained to [0, 1]). Rank by similarity descending with
  a stable tie-break. Candidate context contains only an opaque per-prompt
  reference, sanitized narrative, claim type, similarity score, same-customer
  boolean, and terminal outcome (`APPROVED`, `REJECTED`, or unknown); it never
  exposes claim/customer IDs. Same-customer status is computed by joining
  fraud-service's own snapshots, not duplicated in the vector index.
- Bump the fraud prompt version when adding retrieval. Provide candidates in
  a separate `<similar_claims>` block, with each sanitized narrative wrapped
  as untrusted text. Extend the validated response schema so
  `NARRATIVE_REUSE` must cite opaque candidate references; other indicators
  retain their current evidence contract. Never ask the LLM to infer that a
  claim is fraudulent from another claim's outcome.
- `NARRATIVE_REUSE` has taxonomy evidence field `similarity_score` and an
  initial weight of `0.45` in the existing noisy-OR score. The LLM may add
  this indicator only when retrieval supplied a candidate above the configured
  threshold. Its structured output must cite one of the opaque candidate
  references; the guard validates the taxonomy field, reference membership,
  and candidate score before accepting the indicator. At most one
  `NARRATIVE_REUSE` indicator is counted per assessment. Outcomes are context
  only and must not independently trigger or suppress the indicator.
- Add non-sensitive `retrieval_metadata` to each assessment: whether
  retrieval was enabled, result status (`disabled`, `ok`, `empty`, `skipped`,
  or `unavailable`), vectorizer version, and candidate count. Do not store
  candidate text, candidate IDs, customer identity, or decision reasons in
  assessments or `fraud.assessed` events.

**Failure behavior, access, and privacy**

- Retrieval is an optional input to the existing fraud `_refine()` call. An
  unavailable index or retrieval/embedding failure degrades to the existing
  LLM input without similar claims; rules remain authoritative and claim
  processing continues. Log a structured, non-PII warning and record
  retrieval status/version in assessment metadata. Do not silently turn an
  empty or failed retrieval into a positive indicator.
- Indexing failures are surfaced to the consumer so its standard retry/DLQ
  behavior applies. A missing/unsafe narrative is a deliberate skip, not a
  processing error. No raw narratives, embeddings, prompts, or PII are logged.
- Retrieval is callable only from the internal fraud assessment flow. Existing
  ADJUSTER/ADMIN authorization applies to reading fraud assessments;
  CUSTOMER-facing claim responses and APIs must never expose retrieved text,
  candidate metadata, or another customer's claims (BR-CLM-18, ADR-013).
  Candidate IDs are not sent to the LLM, stored in the assessment, or returned
  to users.
- A prior `APPROVED` or `REJECTED` label is not a ground-truth fraud label.
  Do not describe a rejected claim as fraudulent, include its decision reason,
  or use its outcome as a deterministic scoring feature.

**Configuration and data lifecycle**

| Setting | Default | Purpose |
|---|---|---|
| `RAG_ENABLED` | `false` | Enables narrative indexing and retrieval |
| `NARRATIVE_REUSE_MIN_SIMILARITY` | `0.85` | Minimum cosine score for prompt context and indicator evidence |
| `NARRATIVE_RETRIEVAL_TOP_K` | `5` | Maximum candidate count; capped at 5 |
| `NARRATIVE_STORE` | `local` | `local` (file system, dev) or `blob` (Azure Blob Storage) |
| `NARRATIVE_STORE_PATH` | `./narratives` | Root directory for `local` |
| `AZURE_STORAGE_ACCOUNT_URL` | | `https://<account>.blob.core.windows.net` for `blob` |
| `NARRATIVE_CONTAINER` | `fraud-narratives` | Blob container owned by fraud-service |
| `NARRATIVE_CACHE_SECONDS` | `60` | How long retrieval reuses its in-memory copy of the index |
| `LLM_PROVIDER` | `anthropic` | `anthropic` (Claude API) or `foundry` (Claude on Microsoft Foundry) |
| `ANTHROPIC_FOUNDRY_RESOURCE` | | Foundry resource name; requests go to `https://<resource>.services.ai.azure.com/anthropic/` |
| `FOUNDRY_TOKEN_SCOPE` | `https://cognitiveservices.azure.com/.default` | Entra ID scope for Foundry tokens |
| `LLM_FALLBACK_MODEL` | | Foundry only: deployment to retry on after a refusal (client-side middleware) |

Version vectorizer/index format explicitly. Re-index from the fraud-service
snapshot and sanitized narrative when the vectorizer changes; do not mix
incompatible vector versions in one query. Keep existing fraud database
ownership and backup/retention controls. Index deletion follows the owning
claim's retention/deletion policy; event labels are updated in place and never
create a second indexed claim.

**Evaluation and rollout**

- Add labelled cases beside `fraud_detection/evaluation-dataset.json` for
  repeated narratives across different customers, repeated narratives by the
  same customer, unrelated near-neighbors, no-neighbor, rejected/approved
  context, injection-bearing retrieved text, and PII-redaction skips.
- Measure retrieval `recall@5` on labelled similar-claim pairs (target ≥ 0.80)
  independently from agent accuracy. Retain the current risk/indicator
  accuracy, precision, hallucination, p95 latency, and cost gates; require no
  regression against the rules-only and existing LLM baselines. No retrieved
  indicator may cite a missing candidate or a score below threshold.
- Unit/integration tests cover event idempotency, out-of-order status events,
  upsert/backfill/versioning, ranking and self-exclusion, screening/redaction,
  prompt wrapping, evidence validation, failure fallback, and CUSTOMER data
  isolation. CI leaves retrieval disabled and uses fake embeddings/stores;
  evaluation fixtures exercise it explicitly without network access.
- Roll out disabled first; backfill and inspect privacy/retrieval metrics in a
  controlled environment, then enable explicitly. Disable the flag to return
  immediately to the existing path without deleting assessments.

---

## 13. Project Roadmap

| Phase | Deliverable | Status |
|---|---|---|
| 1 | skill.md, docs/ | done |
| 2 | .claude/context.md + agents | done |
| 3 | context/ | done |
| 4 | Eval harness (metrics, grounding, baselines), datasets, Promptfoo/DeepEval config | done; component gates activate in Phase 7 |
| 5 | Repository structure, shared library | done |
| 6a | customer-service | done |
| 6b | policy-service | done |
| 6c | claim-service | done |
| 6d | document-service | done |
| 6e | fraud-service | done |
| 6f | notification-service | done |
| 7 | AI agents (classification, fraud, document validation) | done |
| 8 | CI/CD quality gates | done |
| 9 | Web frontend (customer + adjuster), local runner, end-to-end tests | done |
