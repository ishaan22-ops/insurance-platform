import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from insurance_common.auth import Role, create_access_token
from insurance_common.events import InMemoryPublisher
from tests.support import FakeClaimClient, FakeCustomerClient, claim


@pytest.fixture
def publisher() -> InMemoryPublisher:
    return InMemoryPublisher()


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        storage_root=str(tmp_path / "files"),
        env="test",
        jwt_secret="document-test-secret-at-least-32-bytes",
        max_upload_bytes=1024 * 1024,
        max_documents_per_claim=3,
    )


@pytest.fixture
def claims() -> FakeClaimClient:
    return FakeClaimClient(
        claim(),
        claim("clm-2", customer_id="cust-2"),
        claim("clm-closed", status="APPROVED"),
        claim("clm-3"),
    )


@pytest.fixture
def client(settings, publisher, claims) -> TestClient:
    app = create_app(
        settings=settings,
        publisher=publisher,
        claim_client=claims,
        customer_client=FakeCustomerClient(),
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
