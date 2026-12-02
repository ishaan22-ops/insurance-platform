# fraud-service: API Specification

Base URL `http://localhost:8005`, prefix `/api/v1`, JWT Bearer except `/health`.

## Assessment (response)

```json
{
  "claim_id": "uuid", "version": 1,
  "risk_score": 0.725, "risk_level": "HIGH", "requires_review": true,
  "indicators": [ { "code": "EARLY_CLAIM", "evidence_field": "policy_age_days", "detail": "incident 6 days after cover began" } ],
  "classification": { "category": "COLLISION", "severity": "MEDIUM", "confidence": 0.8 },
  "explanation": "…",
  "source": "rules", "classification_source": "rules",
  "model": null, "prompt_versions": { "classification": 1, "fraud": 1 },
  "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "latency_ms": 2.1,
  "trigger": "claim.submitted", "created_at": "2026-12-01T10:00:01Z",
  "retrieval": { "status": "disabled", "vectorizer_version": null, "candidate_count": 0 }
}
```

`trigger` ∈ `claim.submitted`, `document.validated`, `manual`.

## Endpoints

| Method & path | Roles | Success | Errors |
|---|---|---|---|
| `GET /health` | public | 200 | |
| `POST /api/v1/fraud/assess` body `{ "claim_id": "…" }` | ADJUSTER / ADMIN / SYSTEM | 200 Assessment (new version), event `fraud.assessed` | 403, 404 `CLAIM_NOT_FOUND`, 422 |
| `GET /api/v1/fraud/assessments/{claim_id}` | ADJUSTER / ADMIN | 200 `{ "latest": Assessment, "history": [Assessment] }` (history oldest first) | 403, 404 `ASSESSMENT_NOT_FOUND` |

## Events consumed (queue `fraud-service.events`)

| Event | Effect |
|---|---|
| claim.submitted | store snapshot, assess (BR-FRS-01..03) |
| document.validated | BR-FRS-05 |

Queue `fraud-service.narrative-index` (process `python -m app.index_consumer`, only when `RAG_ENABLED=true`):

| Event | Effect |
|---|---|
| claim.submitted | index the sanitized narrative (BR-FRS-12) |
| claim.status_changed | attach APPROVED / REJECTED outcome (BR-FRS-13) |

## Events produced

| Event | data |
|---|---|
| fraud.assessed | `claim_id, customer_id, version, risk_score, risk_level, requires_review, indicators[] (codes), category, severity, source, trigger` |

Consumer process: `python -m app.consumer`.
