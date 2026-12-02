# Agent Context Entry Point

Every agent working in this repository MUST read these documents, in this
order, before producing specifications, code, tests or reviews:

1. `skill.md`: master specification (requirements, contracts, standards)
2. `context/business-context.md`: goals and mandatory business rules
3. `context/insurance-domain.md`: claim lifecycle, policy states, canonical rules BR-*
4. `context/glossary.md`: domain vocabulary
5. `context/technical-context.md`: stack and repo conventions
6. `context/architecture-rules.md`: hard rules AR-*
7. `context/coding-standards.md`: code style, layering, errors, logging, tests
8. `docs/architecture.md`, `docs/service-map.md`, `docs/event-flow.md`
9. The target service's `services/<name>/specs/*`

## Non-negotiables (summary; full text in the files above)

- **Spec before code** (AR-01). If a spec is missing, write or update it first.
- Claim lifecycle: `SUBMITTED → IN_REVIEW → APPROVED | REJECTED → CLOSED`.
- Policy states: `ACTIVE`, `EXPIRED`, `CANCELLED`.
- BR-CLM-01 claims require an ACTIVE policy.
- BR-CLM-02 claims above ₹50,000 require an FIR.
- BR-POL-01 a cancelled policy cannot be renewed.
- BR-FRD-01 fraud review required above a configurable threshold.
- Database per service; events after commit; no PII in logs or events.

## Workflow

```
specification-engineer  →  architect (review)  →  backend-engineer
        →  qa-engineer  →  security-engineer  →  (fraud-ai-engineer for AI components)
```

A service is "done" only when: specs exist, implementation matches specs,
all test scenarios are automated and passing, Dockerfile builds, and the
security checklist passes.
