from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from insurance_common.events import InMemoryPublisher
from tests.support import TEST_ITERATIONS, FakeClock, registration_payload


@pytest.fixture
def clock() -> FakeClock:
    # Anchored to real time: tokens issued here are validated by PyJWT against the wall clock.
    return FakeClock(datetime.now(UTC).replace(microsecond=0))


@pytest.fixture
def publisher() -> InMemoryPublisher:
    return InMemoryPublisher()


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        password_hash_iterations=TEST_ITERATIONS,
        env="test",
        jwt_secret="integration-test-secret-at-least-32-bytes",
    )


@pytest.fixture
def client(settings, publisher, clock) -> TestClient:
    app = create_app(settings=settings, publisher=publisher, clock=clock)
    with TestClient(app) as c:
        yield c
    app.state.engine.dispose()


@pytest.fixture
def registered(client) -> dict:
    response = client.post("/api/v1/customers/register", json=registration_payload())
    assert response.status_code == 201
    return response.json()


@pytest.fixture
def token(client, registered) -> str:
    response = client.post(
        "/api/v1/auth/login", json={"email": "asha.rao@example.com", "password": "Secret123"}
    )
    return response.json()["access_token"]


@pytest.fixture
def auth(token) -> dict:
    return {"Authorization": f"Bearer {token}"}
