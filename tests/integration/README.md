# Cross-service integration tests

Multi-service flows (e.g. register → buy policy → submit claim → fraud assessed →
notification) run here, wiring services in-process with `tests/service_loader.py`
and an in-memory event bus.

Each flow is added when its second participating service lands.

| Test | Services |
|---|---|
| `test_claim_journey.py` | customer → policy → claim (real HTTP call claim→policy; events hand-delivered) |

Single-service integration tests live in `services/<name>/tests/integration`.
