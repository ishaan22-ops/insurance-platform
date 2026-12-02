import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from insurance_common.auth import Role, create_access_token
from insurance_common.events import InMemoryPublisher
from tests.support import FakeClock


@pytest.fixture
def publisher() -> InMemoryPublisher:
    return InMemoryPublisher()


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        env="test",
        jwt_secret="fraud-test-secret-at-least-32-bytes!!",
    )


@pytest.fixture
def app(settings, publisher, clock):
    application = create_app(settings=settings, publisher=publisher, clock=clock)
    yield application
    application.state.engine.dispose()


@pytest.fixture
def client(app) -> TestClient:
    with TestClient(app) as c:
        yield c


@pytest.fixture
def headers(settings):
    def make(subject: str = "adj-1", role: Role = Role.ADJUSTER) -> dict:
        token, _ = create_access_token(subject, role, settings.jwt)
        return {"Authorization": f"Bearer {token}"}

    return make
