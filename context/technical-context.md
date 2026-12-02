# Technical Context

## Stack (fixed; do not substitute without an ADR)

| Concern | Choice |
|---|---|
| Language | Python 3.12 (code must also run on newer 3.x for local dev) |
| Web | FastAPI + Uvicorn |
| Validation | Pydantic v2, pydantic-settings |
| ORM | SQLAlchemy 2.x (typed `Mapped[]` style) |
| Database | SQLite per service (dev/test) |
| Messaging | RabbitMQ (pika), topic exchange `insurance.events` |
| Files | Local filesystem behind `StorageBackend` |
| Auth | JWT via PyJWT (HS256 dev) |
| Tests | Pytest, FastAPI TestClient (httpx) |
| AI evals | Pytest harness + DeepEval + Promptfoo |
| Lint/format | Ruff |
| Security scan | Bandit, pip-audit |
| Containers | Docker, docker-compose for local stack |
| Logging | stdlib `logging` + JSON formatter from `insurance_common.logging` |

## Repository layout

```
insurance-platform/
  skill.md                 master spec
  .claude/                 agent definitions + context entrypoint
  docs/                    architecture, service map, event flows
  context/                 business, domain, technical, standards, glossary
  shared/                  insurance_common library (cross-cutting only)
  services/<name>/
    specs/                 api-spec, business-rules, acceptance-criteria, test-scenarios, database-schema
    app/                   service code (Clean Architecture layers)
    tests/unit, tests/integration
    Dockerfile, requirements.txt, pyproject.toml
  tests/                   cross-service: integration, api-contract, ai-evals, performance
  scripts/                 dev tooling
```

## Running locally

```bash
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
pip install -e shared
cd services/customer-service && uvicorn app.main:app --port 8001 --reload
pytest services/customer-service
```

`EVENT_BUS=memory` (default) means no RabbitMQ is needed for dev/tests.
`docker compose up` brings up RabbitMQ and all built services.

## Service conventions

- Package name inside each service is `app` (each service is its own deployable root).
- Settings class `Settings` in `app/config.py`, env-prefixed by nothing, read once via `get_settings()` (lru_cache).
- `create_app(settings=None, publisher=None)` factory in `app/main.py` so tests inject config and fakes.
- DB session per request via dependency; repository receives the session.
- Health: `GET /health`.
- OpenAPI exposed at `/docs` in non-prod.
