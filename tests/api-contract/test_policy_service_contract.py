"""PS-TC-10/28/29 at contract level: responses match services/policy-service/specs/api-spec.md."""

import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from service_loader import load_service

from insurance_common.auth import Role, create_access_token
from insurance_common.events import InMemoryPublisher

pytestmark = pytest.mark.contract

CONTRACT = json.loads(
    (Path(__file__).parent / "contracts" / "policy-service.json").read_text(encoding="utf-8")
)
SCHEMAS = CONTRACT["schemas"]
MONEY = re.compile(r"^\d+\.\d{2}$")
YEAR = datetime.now(UTC).year

PURCHASE = {
    "vehicle": {
        "registration_number": "MH12AB1234",
        "vehicle_type": "PRIVATE_CAR",
        "make": "Maruti",
        "model": "Baleno",
        "manufacture_year": YEAR - 2,
        "engine_cc": 1197,
        "ex_showroom_price": "700000",
    },
    "coverage_type": "COMPREHENSIVE",
    "claim_free_years": 1,
}


@pytest.fixture(scope="module")
def client_and_auth(tmp_path_factory):
    main = load_service("policy-service")
    from app.config import Settings

    db = tmp_path_factory.mktemp("contract") / "policy.db"
    settings = Settings(
        database_url=f"sqlite:///{db}", jwt_secret="contract-test-secret-at-least-32-bytes"
    )
    app = main.create_app(settings=settings, publisher=InMemoryPublisher())
    token, _ = create_access_token("contract-customer", Role.CUSTOMER, settings.jwt)
    with TestClient(app) as c:
        yield c, {"Authorization": f"Bearer {token}"}
    app.state.engine.dispose()


@pytest.fixture(scope="module")
def policy(client_and_auth) -> dict:
    client, auth = client_and_auth
    response = client.post("/api/v1/policies", json=PURCHASE, headers=auth)
    assert response.status_code == 201
    return response.json()


def assert_shape(body: dict, schema: str) -> None:
    assert set(body) == set(SCHEMAS[schema]), f"{schema} keys differ from contract"
    for key in CONTRACT["money_fields"]:
        if key in body:
            assert MONEY.match(body[key]), f"{key}={body[key]!r} is not a 2-dp money string"


def test_openapi_exposes_exactly_the_documented_endpoints(client_and_auth):
    client, _ = client_and_auth
    paths = client.get("/openapi.json").json()["paths"]
    implemented = {(m.upper(), p) for p, ops in paths.items() for m in ops}
    assert implemented == {(e["method"], e["path"]) for e in CONTRACT["endpoints"]}


def test_quote_contract(client_and_auth):
    client, auth = client_and_auth
    body = client.post("/api/v1/policies/quote", json=PURCHASE, headers=auth).json()
    assert_shape(body, "Quote")
    assert_shape(body["premium"], "PremiumBreakdown")


def test_policy_contract(policy):
    assert_shape(policy, "Policy")
    assert_shape(policy["vehicle"], "Vehicle")
    assert_shape(policy["premium"], "PremiumBreakdown")
    for term in policy["terms"]:
        assert_shape(term, "PolicyTerm")
    assert re.match(r"^MOT-\d{4}-\d{6}$", policy["policy_number"])


def test_list_contract(client_and_auth, policy):
    client, auth = client_and_auth
    body = client.get("/api/v1/policies", headers=auth).json()
    assert_shape(body, "PolicyList")
    assert_shape(body["items"][0], "Policy")


@pytest.mark.parametrize(
    ("method", "path", "status", "code"),
    [
        ("GET", "/api/v1/policies/unknown", 404, "POLICY_NOT_FOUND"),
        ("POST", "/api/v1/policies/unknown/renew", 404, "POLICY_NOT_FOUND"),
    ],
)
def test_error_envelope_contract(client_and_auth, method, path, status, code):
    client, auth = client_and_auth
    response = client.request(method, path, headers=auth)
    assert response.status_code == status
    error = response.json()["error"]
    assert set(SCHEMAS["Error"]) <= set(error)
    assert error["code"] == code
