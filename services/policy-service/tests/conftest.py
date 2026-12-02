from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from insurance_common.auth import Role, create_access_token
from insurance_common.events import InMemoryPublisher
from tests.support import FakeClock


@pytest.fixture
def clock() -> FakeClock:
    # Business clock only; tokens are minted against the wall clock so advancing this is safe.
    return FakeClock(datetime.now(UTC).replace(microsecond=0))


@pytest.fixture
def publisher() -> InMemoryPublisher:
    return InMemoryPublisher()


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        env="test",
        jwt_secret="policy-test-secret-at-least-32-bytes",
    )


@pytest.fixture
def client(settings, publisher, clock) -> TestClient:
    app = create_app(settings=settings, publisher=publisher, clock=clock)
    with TestClient(app) as c:
        yield c
    app.state.engine.dispose()


@pytest.fixture
def headers(settings):
    def make(subject: str = "cust-1", role: Role = Role.CUSTOMER) -> dict:
        token, _ = create_access_token(subject, role, settings.jwt)
        return {"Authorization": f"Bearer {token}"}

    return make
