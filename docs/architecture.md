# Architecture

## Style

Event-driven microservices. Each service follows Clean Architecture
internally and owns its own data. Synchronous REST is used for queries
that must be answered immediately (e.g. "is this policy active?"); state
changes propagate through RabbitMQ events.

```mermaid
flowchart LR
    C[Browser: React UI] -->|one origin| GW[Vite proxy / nginx]
    GW -->|REST + JWT| CS[customer-service :8001]
    GW --> PS[policy-service :8002]
    GW --> CL[claim-service :8003]
    GW --> DS[document-service :8004]
    GW --> FS[fraud-service :8005]
    GW --> NS[notification-service :8006]

    CL -->|GET policy, timeout 3s| PS

    CS -. events .-> MQ[(RabbitMQ<br/>insurance.events)]
    PS -. events .-> MQ
    CL -. events .-> MQ
    DS -. events .-> MQ
    FS -. events .-> MQ
    MQ -. events .-> NS
    MQ -. claim.submitted, document.validated, claim.status_changed .-> FS
    MQ -. events .-> CL

    CS --- CSDB[(customer.db)]
    PS --- PSDB[(policy.db)]
    CL --- CLDB[(claim.db)]
    DS --- DSDB[(document.db)]
    DS --- FILES[[local file storage]]
    FS --- FSDB[(fraud.db<br/>snapshots + assessments + narrative index)]
    NS --- NSDB[(notification.db)]
    FS -->|LLM API| LLM[(Claude)]
    DS -->|LLM API| LLM
```

## Internal layering (every service)

```
app/
  main.py        composition root: builds app, wires dependencies, middleware
  config.py      Settings (pydantic-settings, env-driven)
  api.py         FastAPI routers: parse, authorize, call service, map errors
  schemas.py     Pydantic request/response models (the API contract)
  service.py     Use cases + business rules. No FastAPI, no SQL.
  repository.py  Persistence. Only layer that touches SQLAlchemy sessions.
  models.py      SQLAlchemy ORM models (the database schema)
  domain.py      Enums, domain errors, pure functions
```

Dependency direction: `api -> service -> repository -> models`. The service
layer depends on abstractions (repository, event publisher, clock) that are
injected, so unit tests run with fakes.

## Shared library (`shared/insurance_common`)

Cross-cutting code only, never business logic:

| Module | Purpose |
|---|---|
| `logging.py` | JSON log formatter, correlation-ID context and `correlation_scope`, request logging middleware |
| `auth.py` | JWT issue/verify, `Principal`, FastAPI auth dependencies, role checks |
| `events.py` | Event envelope, publishers (RabbitMQ / in-memory), `run_consumer` with retry (3 attempts) and DLQ, testable `process_message` |
| `time.py` | IST business date |
| `api_types.py` | `MoneyOut` (2-dp string) and `money_str` for events |
| `errors.py` | `DomainError` hierarchy and uniform error envelope handlers |
| `config.py` | `ServiceSettings` base (DB, JWT, event bus, prod secret guard); services subclass it |
| `db.py` | `UTCDateTime` and `Money` (paise) column types, engine/session helpers, `get_session` dependency |
| `web.py` | `create_service_app()`: logging, middleware, error handlers, `/health`, `app.state` wiring |
| `llm.py` | `LLMClient` protocol, `AnthropicLLMClient` (structured outputs, refusal fallback, timeout), `FakeLLMClient`, cost |
| `prompt_safety.py` | Prompt-injection screening of untrusted text (SEC-10) |
| `prompts.py` | Loads versioned system prompts from each agent's `prompt.md` |

Each service's Docker image copies and installs `shared/` alongside the
service, so services stay independently buildable and deployable.

## Key decisions

| ADR | Decision | Reason |
|---|---|---|
| 001 | Database-per-service, SQLite in dev | Independence; zero-setup local dev |
| 002 | JWT issued by customer-service, verified locally everywhere | No auth round-trip per request |
| 003 | RabbitMQ topic exchange, at-least-once, idempotent consumers | Decoupling, retry, DLQ |
| 004 | Events published after DB commit; publish failure is logged, not fatal (transactional outbox planned) | Write path stays available in dev |
| 005 | AI = rules + LLM hybrid with rules fallback | Deterministic floor, graceful degradation |
| 006 | `EVENT_BUS=memory` mode | Run and test any service without RabbitMQ |
| 007 | Each consuming service runs a separate consumer process from the same image | API latency unaffected by event backlogs; scale independently |
| 008 | AI off by default (`LLM_ENABLED=false`); rules path is the CI baseline | Deterministic CI, no key needed; live evals are a manual job |
| 009 | Outbound HTTP via `httpx2` | Same stack as Starlette's test client and the Anthropic SDK |
| 010 | Agent datasets live beside the agent (`app/agents/<name>/evaluation-dataset.json`) | Prompt, spec and data version together |
| 011 | `EVENT_BUS=sqlite`: a shared SQLite event log with per-consumer offsets, same retry/DLQ rules as RabbitMQ | Whole platform runs locally and in CI without Docker or a broker (`scripts/dev.py`) |
| 012 | One browser origin: the UI's dev server / nginx routes API prefixes to services | No CORS surface; services stay unaware of the UI |
| 013 | Claim responses hide fraud data from customers (BR-CLM-18) | Customers must not learn fraud scores (consistent with BR-FRS-10) |
| 014 | Opt-in similar-claim retrieval owned by fraud-service; offline hashed n-gram vectors in its own DB | Adds narrative context without an external embedding dependency, cross-service reads, or customer-facing retrieval surface |
| 015 | Narrative index in a fraud-service-owned Azure Blob container; Claude via Microsoft Foundry selectable; Entra ID auth for both | Durable shared index across fraud processes; Azure-native model hosting and identity, no stored keys |
| 016 | Claim documents in a document-service-owned private Azure Blob container, Entra ID auth | Durable, replicated file storage independent of the container's disk; same keys as local storage so migration is a copy |

### ADR-014: Similar-claim retrieval

The Fraud Detection Agent may receive up to five sanitized, similar historical
claim narratives as untrusted context. `RAG_ENABLED=false` by default. A
versioned, deterministic local word/character n-gram embedding and cosine
search avoid sending claim text to an embedding vendor; the fraud-service
consumer maintains the index from `claim.submitted` and outcome metadata from
`claim.status_changed`. The index belongs to `fraud.db`; assessment and index
work remain asynchronous to claim submission.

Only `APPROVED`/`REJECTED` status labels are retained, without decision reasons.
Those labels are context, not fraud ground truth. The `NARRATIVE_REUSE`
indicator is accepted only with a retrieved candidate above the configured
similarity threshold and is subject to the existing indicator validation.
Retrieval failure degrades to the existing fraud-agent input; rules and human
claim decisions remain authoritative.

The source narrative is screened and redacted before persistence; raw
descriptions, direct identifiers, claim/customer IDs in prompt context, and
decision reasons are excluded. Candidates are internal to fraud-service;
customers never receive candidate text or metadata (BR-CLM-18 / ADR-013).
Changing the embedding or index format requires a versioned re-index from
fraud-service-owned snapshots and evaluation against retrieval recall and
existing fraud quality gates. The detailed contract is in `skill.md` §12.1.

### ADR-015: Azure Blob Storage index and Microsoft Foundry

Amends ADR-014's storage. The sanitized narrative index moves from `fraud.db`
to an Azure Blob Storage container that only fraud-service reads or writes: one
JSON blob per claim under a vectorizer-version prefix, so re-indexing writes a
new prefix and never mixes versions. Blob storage has no vector search, so the
retriever loads the current version's entries, caches them in memory for
`NARRATIVE_CACHE_SECONDS`, and ranks by cosine itself. This suits the expected
volume (tens of thousands of claims); beyond that, move ranking to Azure AI
Search behind the same `NarrativeStore` protocol.

State that must commit atomically with event handling stays in `fraud.db`:
`pending_claim_outcomes`, the index consumer's processed-event markers, and
assessment retrieval metadata. Index writes run in their own consumer process
(`app.index_consumer`), so a storage outage only delays indexing; assessments
then see a slightly stale index or retrieve nothing, and fall back as ADR-014
describes.

`LLM_PROVIDER=foundry` sends the agents' Claude calls to Microsoft Foundry
through the SDK's `AnthropicFoundry` client. Foundry does not support the
server-side refusal fallback, so the client registers the SDK's client-side
fallback middleware when `LLM_FALLBACK_MODEL` names a deployment; otherwise a
refusal falls back to rules as before. Blob storage and Foundry both use
Microsoft Entra ID (`DefaultAzureCredential`: `az login` locally, managed
identity when deployed). Required roles: *Storage Blob Data Contributor* on the
container and *Cognitive Services User* on the Foundry resource. Embeddings
remain local, so no claim text is sent anywhere for embedding.

### ADR-016: Claim documents in Azure Blob Storage

`STORAGE_BACKEND=blob` stores uploaded claim documents in a private container
(`DOCUMENTS_CONTAINER`, default `claim-documents`) that only document-service
accesses, using Microsoft Entra ID (`DefaultAzureCredential`, role *Storage
Blob Data Contributor*). Blob names are the same generated keys used locally
(`<claim_id>/<document_id>.<ext>`), so `documents.storage_path` needs no
change and `python -m app.cli migrate-files-to-blob` moves existing files by
copying them with a checksum check. Files are never served by URL or SAS: every
download still passes through document-service's ownership checks. Uploads
never overwrite an existing blob. A storage outage fails the request with 503
and leaves no orphan row or blob. The storage account may be shared with
fraud-service's narrative container (ADR-015), but each container has a single
owning service and RBAC can be scoped per container.

### ADR-017: OpenAI-compatible Foundry models and key-based Azure access

`LLM_PROVIDER=foundry-openai` sends agent calls to a Foundry deployment through
its OpenAI-compatible endpoint (`/openai/v1/`) with the official `openai` SDK.
This allows open-weight models such as `gpt-oss-20b`. `LLM_BASE_URL` takes any
Foundry endpoint link and is normalised to the resource's `/openai/v1/` path.
The client asks for JSON output and also puts the schema in the system prompt.
Agents still validate every answer and fall back to rules on any failure
(AR-13/14).

These models read text only. The client drops file blocks. The client reports
`supports_files = false`, so when the extractor found no text in a document
(a scan or photo), document validation keeps the rules result
(`fallback_reason = model_cannot_read_files`). The model never passes judgement
on a file it could not see.

Entra ID remains the default for both Blob storage and Foundry. When a
deployment cannot use RBAC, these secrets can be used instead:

- `LLM_API_KEY` for the Foundry endpoint;
- `AZURE_STORAGE_CONNECTION_STRING` for Blob, holding an account key or a SAS.

Both settings are `SecretStr`, are never logged, and are read from the
environment or a git-ignored `.env` file. A connection string takes precedence
over `AZURE_STORAGE_ACCOUNT_URL`.
