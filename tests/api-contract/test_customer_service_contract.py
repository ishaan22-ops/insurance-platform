"""CS-TC-01/12/17/27 at contract level: responses match specs/api-spec.md."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from service_loader import load_service

from insurance_common.events import InMemoryPublisher

pytestmark = pytest.mark.contract

CONTRACT = json.loads(
    (Path(__file__).parent / "contracts" / "customer-service.json").read_text(encoding="utf-8")
)
SCHEMAS = CONTRACT["schemas"]

REGISTRATION = {
    "email": "contract@example.com",
    "password": "Secret123",
    "full_name": "Contract Test",
    "phone": "9876543210",
    "date_of_birth": "1990-01-01",
    "address": {"line1": "1 Road", "city": "Pune", "state": "MH", "pincode": "411001"},
}


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    main = load_service("customer-service")
    from app.config import Settings

    db = tmp_path_factory.mktemp("contract") / "customer.db"
    settings = Settings(
        database_url=f"sqlite:///{db}",
        password_hash_iterations=1000,
        jwt_secret="contract-test-secret-at-least-32-bytes",
    )
    app = main.create_app(settings=settings, publisher=InMemoryPublisher())
    with TestClient(app) as c:
        yield c
    app.state.engine.dispose()


@pytest.fixture(scope="module")
def token(client) -> str:
    assert client.post("/api/v1/customers/register", json=REGISTRATION).status_code == 201
    body = client.post(
        "/api/v1/auth/login",
        json={"email": REGISTRATION["email"], "password": REGISTRATION["password"]},
    ).json()
    return body["access_token"]


def assert_shape(body: dict, schema: str) -> None:
    assert set(body) == set(SCHEMAS[schema]), f"{schema} keys differ from contract"
    assert not set(body) & set(CONTRACT["forbidden_response_fields"])


def test_openapi_exposes_exactly_the_documented_endpoints(client):
    paths = client.get("/openapi.json").json()["paths"]
    implemented = {(m.upper(), p) for p, ops in paths.items() for m in ops}
    documented = {(e["method"], e["path"]) for e in CONTRACT["endpoints"]}
    assert implemented == documented


def test_health_contract(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert_shape(response.json(), "Health")


def test_register_contract(client):
    payload = {**REGISTRATION, "email": "contract2@example.com"}
    response = client.post("/api/v1/customers/register", json=payload)
    assert response.status_code == 201
    assert "Location" in response.headers
    body = response.json()
    assert_shape(body, "Customer")
    assert_shape(body["address"], "Address")


def test_login_contract(client, token):
    response = client.post(
        "/api/v1/auth/login",
        json={"email": REGISTRATION["email"], "password": REGISTRATION["password"]},
    )
    assert response.status_code == 200
    assert_shape(response.json(), "TokenResponse")
    assert response.json()["token_type"] == "bearer"


def test_me_contract(client, token):
    response = client.get("/api/v1/customers/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert_shape(response.json(), "Customer")


@pytest.mark.parametrize(
    ("method", "path", "body", "status", "code"),
    [
        ("GET", "/api/v1/customers/me", None, 401, "AUTHENTICATION_REQUIRED"),
        (
            "POST",
            "/api/v1/auth/login",
            {"email": "x@y.in", "password": "Nope1234"},
            401,
            "INVALID_CREDENTIALS",
        ),
        ("POST", "/api/v1/customers/register", {"email": "bad"}, 422, "VALIDATION_ERROR"),
    ],
)
def test_error_envelope_contract(client, method, path, body, status, code):
    response = client.request(method, path, json=body)
    assert response.status_code == status
    assert set(response.json()) == {"error"}
    error = response.json()["error"]
    assert set(SCHEMAS["Error"]) <= set(error)
    assert error["code"] == code
