"""CL-TC-30 at contract level: responses match services/claim-service/specs/api-spec.md."""

import json
import re
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from service_loader import load_service

from insurance_common.auth import Role, create_access_token
from insurance_common.events import InMemoryPublisher

pytestmark = pytest.mark.contract

CONTRACT = json.loads(
    (Path(__file__).parent / "contracts" / "claim-service.json").read_text(encoding="utf-8")
)
SCHEMAS = CONTRACT["schemas"]
TODAY = datetime.now(UTC).date()


@pytest.fixture(scope="module")
def ctx(tmp_path_factory):
    main = load_service("claim-service")
    from app.config import Settings
    from app.domain import PolicySnapshot, PolicyTermSnapshot

    class StubPolicies:
        def get_policy(self, policy_id, token):
            term = PolicyTermSnapshot(
                TODAY - timedelta(days=30), TODAY + timedelta(days=330), Decimal("500000")
            )
            return PolicySnapshot(
                "pol-1",
                "MOT-2026-000001",
                "cust-1",
                "MH12AB1234",
                "ACTIVE",
                "COMPREHENSIVE",
                [term],
            )

    db = tmp_path_factory.mktemp("contract") / "claim.db"
    settings = Settings(
        database_url=f"sqlite:///{db}", jwt_secret="contract-test-secret-at-least-32-bytes"
    )
    app = main.create_app(
        settings=settings, publisher=InMemoryPublisher(), policy_client=StubPolicies()
    )

    def auth(subject="cust-1", role=Role.CUSTOMER):
        return {"Authorization": f"Bearer {create_access_token(subject, role, settings.jwt)[0]}"}

    with TestClient(app) as c:
        yield c, auth
    app.state.engine.dispose()


@pytest.fixture(scope="module")
def claim(ctx) -> dict:
    client, auth = ctx
    response = client.post(
        "/api/v1/claims",
        json={
            "policy_id": "pol-1",
            "claim_type": "GLASS",
            "incident_date": (TODAY - timedelta(days=1)).isoformat(),
            "incident_location": "Pune",
            "description": "Windshield cracked by a stone.",
            "claimed_amount": "12000",
        },
        headers=auth(),
    )
    assert response.status_code == 201, response.text
    return response.json()


def assert_shape(body: dict, schema: str) -> None:
    assert set(body) == set(SCHEMAS[schema]), f"{schema} keys differ from contract"


def test_openapi_exposes_exactly_the_documented_endpoints(ctx):
    client, _ = ctx
    paths = client.get("/openapi.json").json()["paths"]
    implemented = {(m.upper(), p) for p, ops in paths.items() for m in ops}
    assert implemented == {(e["method"], e["path"]) for e in CONTRACT["endpoints"]}


def test_claim_contract(ctx, claim):
    client, auth = ctx
    assert_shape(claim, "Claim")
    assert claim["fraud"] is None  # customer view
    staff = client.get(f"/api/v1/claims/{claim['id']}", headers=auth("adj", Role.ADJUSTER)).json()
    assert_shape(staff["fraud"], "Fraud")
    assert re.match(r"^CLM-\d{4}-\d{6}$", claim["claim_number"])
    assert claim["claimed_amount"] == "12000.00"
    date.fromisoformat(claim["incident_date"])


def test_list_and_history_contract(ctx, claim):
    client, auth = ctx
    listed = client.get("/api/v1/claims", headers=auth()).json()
    assert_shape(listed, "ClaimList")
    history = client.get(f"/api/v1/claims/{claim['id']}/history", headers=auth()).json()
    assert_shape(history["items"][0], "StatusHistoryEntry")


@pytest.mark.parametrize(
    ("path", "body", "status", "code"),
    [
        ("/api/v1/claims/unknown/transition", {"to_status": "IN_REVIEW"}, 404, "CLAIM_NOT_FOUND"),
        (
            "/api/v1/claims/unknown/fraud-review",
            {"outcome": "CLEARED", "notes": "ok!"},
            404,
            "CLAIM_NOT_FOUND",
        ),
    ],
)
def test_error_envelope_contract(ctx, path, body, status, code):
    client, auth = ctx
    response = client.post(path, json=body, headers=auth("adj", Role.ADJUSTER))
    assert response.status_code == status
    error = response.json()["error"]
    assert set(SCHEMAS["Error"]) <= set(error)
    assert error["code"] == code
