# Architecture Rules

Hard rules. A change that breaks one needs an ADR in `docs/architecture.md`.

| ID | Rule |
|---|---|
| AR-01 | **Spec first.** No endpoint, field, rule or event without a matching entry in the service's `specs/`. |
| AR-02 | **Database per service.** A service never connects to another service's database. |
| AR-03 | **No shared business logic.** `shared/` holds only cross-cutting code (logging, auth, events, errors). |
| AR-04 | **Layering.** `api -> service -> repository -> models`. No skipping layers, no upward imports. |
| AR-05 | **Sync calls are bounded.** Every outbound HTTP call has a timeout (≤ 3 s) and a defined failure behaviour. |
| AR-06 | **Events after commit.** Publish only after the DB transaction commits. Payloads contain no PII beyond names. |
| AR-07 | **Idempotent consumers.** Consumers dedupe on `event_id`. |
| AR-08 | **Stateless services.** No in-process state that must survive a restart (except caches). |
| AR-09 | **Config by env.** All environment-specific values come from `Settings`; no hard-coded hosts, secrets, thresholds. |
| AR-10 | **Auth everywhere.** Every non-public endpoint validates JWT and enforces role and object ownership. |
| AR-11 | **Uniform errors.** All errors use the shared envelope with a stable `code`. |
| AR-12 | **Observability.** Request logging middleware + correlation ID on every service. |
| AR-13 | **AI is advisory.** AI output never directly changes claim state; it is stored as an assessment and enforced through rules (BR-FRD-01). |
| AR-14 | **AI outputs are validated.** LLM responses are parsed into Pydantic models; invalid output falls back to rules. |
| AR-15 | **Independent deployability.** Each service builds with its own Dockerfile and starts with only its own env vars. |
| AR-16 | **API versioning.** Breaking changes require `/api/v2`; additive changes only within a version. |
