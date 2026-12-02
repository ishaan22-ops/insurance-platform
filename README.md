# Motor Insurance Claims Management Platform

Spec-driven microservices platform: customers register, buy motor policies, file and track
claims, upload documents and get notified; AI agents classify claims, score fraud and validate
documents, always advisory and always with a deterministic rules fallback.

Start with **[skill.md](skill.md)** (master spec), then [.claude/context.md](.claude/context.md).

## Services

| Service | Port | Owns | Talks to |
|---|---|---|---|
| customer-service | 8001 | accounts, login (JWT issuer) | publishes events |
| policy-service | 8002 | quotes, policies, terms, renewals | publishes events |
| claim-service | 8003 | claims, lifecycle, approval gates | policy-service (HTTP); fraud and document events |
| document-service | 8004 | files, Document Validation Agent | claim and customer services (HTTP) |
| fraud-service | 8005 | Claim Classification and Fraud Detection agents | claim and document events |
| notification-service | 8006 | customer inbox, adjuster alerts | all domain events |

## Status

All eight phases are implemented. Every service has specs (`services/<name>/specs/`), Clean
Architecture code, unit and integration tests, a Dockerfile, and (where it consumes events) a
consumer process.

| Suite | Tests | Coverage |
|---|---|---|
| customer-service | 92 | 98 % |
| policy-service | 98 | 99 % |
| claim-service | 96 | 99 % |
| document-service | 68 | 97 % |
| fraud-service | 75 | 97 % |
| notification-service | 16 | 99 % |
| root: shared library, cross-service journeys, API contracts, AI harness, performance | 93 (+1 live-only) | n/a |

Every scenario in every `test-scenarios.md` has a named test (`python scripts/check_traceability.py`).

## Quick start

Everything locally, no Docker needed (two terminals):

```bash
python -m venv .venv && .venv/Scripts/activate      # Windows (source .venv/bin/activate elsewhere)
pip install -r requirements-dev.txt -e shared
python scripts/dev.py                               # 6 APIs + 3 consumers on a SQLite event bus

cd frontend && npm install && npm run dev           # UI at http://localhost:5173
```

Open http://localhost:5173 and register as a customer, or sign in as the demo adjuster
`adjuster@insurer.example` / `Adjuster123`. Data lives in `.dev/` (`python scripts/dev.py --reset`
starts clean). `python scripts/e2e_smoke.py` checks the running stack end to end.

Full stack in containers with RabbitMQ (UI at http://localhost:8080):

```bash
JWT_SECRET=$(openssl rand -hex 32) docker compose up --build
# Turn the AI agents on: LLM_ENABLED=true ANTHROPIC_API_KEY=... docker compose up --build
```

See [frontend/README.md](frontend/README.md) for what each role can do in the UI.

## Tests and quality gates

```bash
cd services/<name> && pytest --cov        # one service (unit + integration, coverage gate 85 %)
pytest                                    # root: shared library, journeys, contracts, AI harness, perf
pytest -m aieval                          # AI evaluation harness only
EVAL_LIVE=1 pytest -m aieval              # same gates against the real model (needs API key)
python scripts/check_traceability.py      # every spec scenario has a test
python scripts/update_eval_baselines.py   # after an intentional agent, prompt or dataset change
ruff check . && ruff format --check .
bandit -r services shared -x '*/tests/*'
```

CI (`.github/workflows/ci.yml`): lint → unit → integration → API contract → AI harness →
security scan → Docker build with health smoke test. A manual run with `live_evals` also runs the
harness and Promptfoo against the real model.

## AI components

| Agent | Location |
|---|---|
| Claim Classification | `services/fraud-service/app/agents/claim_classification/` |
| Fraud Detection | `services/fraud-service/app/agents/fraud_detection/` |
| Document Validation | `services/document-service/app/agents/document_validation/` |

Each folder holds `agent.md` (spec), `prompt.md` (versioned prompt, loaded at runtime),
`evaluation-dataset.json` and the code. The harness in `tests/ai-evals/` measures accuracy,
precision, latency, hallucinations, cost and regressions against `baselines/`;
`test_adversarial.py` checks prompt-injection robustness; `deepeval/` and `promptfoo/` cover
LLM-judged and prompt-level evaluation.

### Similar-claim retrieval (RAG) on Azure

The Fraud Detection Agent can compare a claim's description with earlier claims that reuse the
same wording (`skill.md` §12.1, ADR-014/015). It is off by default. The index is a fraud-service
Azure Blob container, Claude can run on Microsoft Foundry, and both authenticate with Microsoft
Entra ID (`az login` locally, managed identity in Azure). No keys are configured.

```bash
# one-time: roles for your identity (or the app's managed identity)
#   Storage Blob Data Contributor  on the storage account or container
#   Cognitive Services User        on the Foundry resource
export RAG_ENABLED=true
export NARRATIVE_STORE=blob AZURE_STORAGE_ACCOUNT_URL=https://<account>.blob.core.windows.net
export LLM_ENABLED=true LLM_PROVIDER=foundry ANTHROPIC_FOUNDRY_RESOURCE=<foundry-resource>
export LLM_MODEL=<claude deployment name>        # e.g. claude-opus-5-5
python scripts/dev.py                            # also starts the narrative index consumer
(cd services/fraud-service && python -m app.cli backfill-narratives)   # index existing claims
```

Without Azure, `NARRATIVE_STORE=local` (the default) keeps the same index under
`.dev/narratives/`. Staff assessment responses show `retrieval.status` (`ok`, `empty`,
`skipped`, `unavailable`, `disabled`) and the candidate count; retrieved text never leaves
fraud-service except inside the prompt.

### Claim documents in Azure Blob Storage

document-service keeps uploaded files on local disk by default. Setting `STORAGE_BACKEND=blob`
stores them in a private Blob container instead (ADR-016, BR-DOC-11/18/19). Authentication uses
Entra ID, with no keys or SAS tokens. Blob names are the same `claim_id/document_id.ext` keys the
database already holds, so switching backends never rewrites rows. Existing blobs are never
overwritten. If storage is unreachable, the upload fails with `503 STORAGE_UNAVAILABLE` and no
document row is created.

```bash
# role: Storage Blob Data Contributor for your identity / the managed identity
export STORAGE_BACKEND=blob AZURE_STORAGE_ACCOUNT_URL=https://<account>.blob.core.windows.net
export DOCUMENTS_CONTAINER=claim-documents      # default
# copy files uploaded while on local storage (idempotent, verifies SHA-256, keeps the source):
(cd services/document-service && python -m app.cli migrate-files-to-blob)
```

### gpt-oss-20b and other OpenAI-compatible Foundry models

`LLM_PROVIDER=foundry-openai` calls a Foundry deployment through its OpenAI-compatible endpoint
(ADR-017). Copy `.env.example` to `.env`, fill in the endpoint link, deployment name and either
a key or nothing (Entra ID), and `python scripts/dev.py` picks it up. These models read text
only: scanned documents with no extractable text keep the rules result.
