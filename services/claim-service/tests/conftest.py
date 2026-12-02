from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from insurance_common.auth import Role, create_access_token
from insurance_common.events import InMemoryPublisher
from tests.support import FakeClock, FakePolicyClient, make_policy


@pytest.fixture
def publisher() -> InMemoryPublisher:
    return InMemoryPublisher()


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        env="test",
        jwt_secret="claim-test-secret-at-least-32-bytes!",
    )


@pytest.fixture
def http_clock() -> FakeClock:
    # Business clock for HTTP tests, anchored to real time because tokens use the wall clock.
    return FakeClock(datetime.now(UTC).replace(microsecond=0))


@pytest.fixture
def policies(http_clock) -> FakePolicyClient:
    from datetime import timedelta

    today = http_clock.now.date()
    return FakePolicyClient(
        make_policy(start=today - timedelta(days=100)),
        make_policy(customer_id="cust-2", policy_id="pol-2", start=today - timedelta(days=100)),
    )


@pytest.fixture
def client(settings, publisher, http_clock, policies) -> TestClient:
    app = create_app(
        settings=settings, publisher=publisher, clock=http_clock, policy_client=policies
    )
    with TestClient(app) as c:
        yield c
    app.state.engine.dispose()


@pytest.fixture
def headers(settings):
    def make(subject: str = "cust-1", role: Role = Role.CUSTOMER) -> dict:
        token, _ = create_access_token(subject, role, settings.jwt)
        return {"Authorization": f"Bearer {token}"}

    return make
