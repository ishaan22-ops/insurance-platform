# Coding Standards

## General

- Python 3.12 syntax: `X | None`, built-in generics (`list[str]`), `match` where clearer.
- Type hints on all public functions. No `Any` in service/domain layers without a comment why.
- Ruff for lint + format (line length 100). Code must pass `ruff check` and `ruff format --check`.
- Small functions; one reason to change per module.
- No dead code, no commented-out code, no TODO without an issue reference.
- Comments explain *why*, not *what*. Reference business rule IDs (`# BR-CLM-02`) where a rule is enforced.

## Naming

| Thing | Convention | Example |
|---|---|---|
| Modules | snake_case | `repository.py` |
| Classes | PascalCase | `CustomerService` |
| Functions/vars | snake_case | `register_customer` |
| Constants | UPPER_SNAKE | `FIR_REQUIRED_ABOVE` |
| Enums | PascalCase class, UPPER values | `ClaimStatus.IN_REVIEW` |
| Error codes | UPPER_SNAKE strings | `EMAIL_ALREADY_REGISTERED` |
| Events | `<entity>.<past_tense>` | `claim.submitted` |
| Tests | `test_<scenario_id>_<behaviour>` | `test_cs_tc_03_duplicate_email_rejected` |

## Layer rules

- `api.py`: no business logic, no ORM. Converts HTTP ↔ schemas, enforces auth, calls service.
- `service.py`: all business rules. Raises `DomainError` subclasses. Never imports FastAPI or SQLAlchemy.
- `repository.py`: the only place using the `Session`. Returns ORM models or None.
- `schemas.py`: Pydantic models with `model_config = ConfigDict(extra="forbid")` on requests.

## Errors

- Raise domain errors (`NotFoundError`, `ConflictError`, `BusinessRuleViolation`, `ForbiddenError`, `AuthenticationError`) with a stable `code`.
- The shared exception handler maps them to HTTP status + error envelope. Never return raw exception text to clients.
- Unexpected exceptions: logged with `logger.exception`, returned as 500 `INTERNAL_ERROR`.

## Logging

```python
logger = logging.getLogger(__name__)
logger.info("customer registered", extra={"event": "customer.registered", "customer_id": c.id})
try:
    ...
except PublishError:
    logger.exception("event publish failed", extra={"event": "customer.registered"})
```

- Use `extra=` for structured fields; never f-string PII into the message.
- See `skill.md` §10 for mandatory fields and the never-log list.

## Money, time, IDs

- Money: `Decimal`, two decimal places, INR. Never `float`.
- Time: `datetime.now(UTC)`; store and emit timezone-aware UTC.
- IDs: `str(uuid.uuid4())`.

## Tests

- Arrange / Act / Assert, one behaviour per test.
- Unit tests use in-memory fakes; integration tests use a temp SQLite file and `InMemoryPublisher`.
- No sleeps, no network, no real LLM calls outside `tests/ai-evals` live mode.
- Each spec scenario ID appears in at least one test name.

## Dependencies

- Pin direct dependencies with compatible ranges in `requirements.txt`.
- New dependency requires justification in the PR description.
