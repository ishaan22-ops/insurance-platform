"""NFR-01: p95 < 300 ms for synchronous CRUD endpoints (in-process, excludes network)."""

import statistics
import time

import pytest
from fastapi.testclient import TestClient
from service_loader import load_service

from insurance_common.events import InMemoryPublisher

pytestmark = pytest.mark.perf

BUDGET_P95_MS = 300
SAMPLES = 60


def p95(samples_ms: list[float]) -> float:
    return statistics.quantiles(samples_ms, n=20)[18]


@pytest.fixture(scope="module")
def client_and_token(tmp_path_factory):
    main = load_service("customer-service")
    from app.config import Settings

    db = tmp_path_factory.mktemp("perf") / "customer.db"
    settings = Settings(
        database_url=f"sqlite:///{db}",
        password_hash_iterations=1000,
        jwt_secret="perf-test-secret-at-least-32-bytes-long",
        log_level="WARNING",
    )
    app = main.create_app(settings=settings, publisher=InMemoryPublisher())
    with TestClient(app) as client:
        client.post(
            "/api/v1/customers/register",
            json={
                "email": "perf@example.com",
                "password": "Secret123",
                "full_name": "Perf Test",
                "phone": "9876543210",
                "date_of_birth": "1990-01-01",
                "address": {"line1": "1 Road", "city": "Pune", "state": "MH", "pincode": "411001"},
            },
        )
        token = client.post(
            "/api/v1/auth/login", json={"email": "perf@example.com", "password": "Secret123"}
        ).json()["access_token"]
        yield client, token
    app.state.engine.dispose()


def measure(fn) -> list[float]:
    fn()  # warm-up
    samples = []
    for _ in range(SAMPLES):
        start = time.perf_counter()
        response = fn()
        samples.append((time.perf_counter() - start) * 1000)
        assert response.status_code < 400
    return samples


def test_get_me_p95_within_budget(client_and_token):
    client, token = client_and_token
    headers = {"Authorization": f"Bearer {token}"}
    assert p95(measure(lambda: client.get("/api/v1/customers/me", headers=headers))) < BUDGET_P95_MS


def test_health_p95_within_budget(client_and_token):
    client, _ = client_and_token
    assert p95(measure(lambda: client.get("/health"))) < BUDGET_P95_MS
