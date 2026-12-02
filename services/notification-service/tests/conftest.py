from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.consumer import make_handler
from app.main import create_app
from insurance_common.auth import Role, create_access_token
from insurance_common.events import Event, InMemoryPublisher


class TickingClock:
    """Each call is one second later, so newest-first ordering is deterministic."""

    def __init__(self) -> None:
        self.now = datetime(2026, 12, 1, 4, 30, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.now += timedelta(seconds=1)
        return self.now


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        env="test",
        jwt_secret="notification-test-secret-32-bytes!!",
    )


@pytest.fixture
def app(settings):
    application = create_app(settings=settings, publisher=InMemoryPublisher(), clock=TickingClock())
    yield application
    application.state.engine.dispose()


@pytest.fixture
def client(app) -> TestClient:
    with TestClient(app) as c:
        yield c


@pytest.fixture
def deliver(app):
    handle = make_handler(app.state.session_factory)

    def send(event_type: str, data: dict, event_id: str | None = None) -> None:
        extra = {"event_id": event_id} if event_id else {}
        handle(Event(event_type=event_type, producer="test", data=data, **extra))

    return send


@pytest.fixture
def headers(settings):
    def make(subject: str = "cust-1", role: Role = Role.CUSTOMER) -> dict:
        token, _ = create_access_token(subject, role, settings.jwt)
        return {"Authorization": f"Bearer {token}"}

    return make
