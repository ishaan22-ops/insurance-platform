"""Cross-service journey: register → log in → buy policy → submit claim → events → adjust.

All three services run in-process with their real HTTP stacks. claim-service reaches
policy-service through its real HttpPolicyClient, routed into policy-service's ASGI app, so the
token forwarding and response parsing are exercised against the actual policy API. Events are
carried between services by hand, standing in for RabbitMQ.
"""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from service_loader import load_service

from insurance_common.auth import Role, create_access_token
from insurance_common.events import InMemoryPublisher

pytestmark = pytest.mark.integration

SECRET = "journey-test-secret-at-least-32-bytes"


@pytest.fixture(scope="module")
def platform(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("journey")
    apps, clients = {}, {}
    publishers = {name: InMemoryPublisher() for name in ("customer", "policy", "claim")}

    main = load_service("customer-service")
    from app.config import Settings as CustomerSettings

    apps["customer"] = main.create_app(
        CustomerSettings(
            database_url=f"sqlite:///{tmp / 'c.db'}",
            jwt_secret=SECRET,
            password_hash_iterations=1000,
        ),
        publisher=publishers["customer"],
    )

    main = load_service("policy-service")
    from app.config import Settings as PolicySettings

    apps["policy"] = main.create_app(
        PolicySettings(database_url=f"sqlite:///{tmp / 'p.db'}", jwt_secret=SECRET),
        publisher=publishers["policy"],
    )
    clients["policy"] = TestClient(apps["policy"]).__enter__()

    main = load_service("claim-service")
    from app.config import Settings as ClaimSettings
    from app.consumer import make_handler
    from app.policy_client import HttpPolicyClient

    policy_http = HttpPolicyClient(
        "http://policy-service", 3.0, transport=clients["policy"]._transport
    )
    claim_settings = ClaimSettings(database_url=f"sqlite:///{tmp / 'cl.db'}", jwt_secret=SECRET)
    apps["claim"] = main.create_app(
        claim_settings, publisher=publishers["claim"], policy_client=policy_http
    )
    clients["customer"] = TestClient(apps["customer"]).__enter__()
    clients["claim"] = TestClient(apps["claim"]).__enter__()
    claim_consumer = make_handler(
        claim_settings, publishers["claim"], apps["claim"].state.session_factory
    )

    yield clients, publishers, claim_consumer

    for client in clients.values():
        client.__exit__(None, None, None)
    for app in apps.values():
        app.state.engine.dispose()


def test_customer_buys_policy_and_files_claim(platform):
    clients, publishers, claim_consumer = platform
    customer, policy, claim = clients["customer"], clients["policy"], clients["claim"]

    # 1. register + login (customer-service)
    registration = {
        "email": "journey@example.com",
        "password": "Secret123",
        "full_name": "Journey Test",
        "phone": "9876543210",
        "date_of_birth": "1990-01-01",
        "address": {"line1": "1 Road", "city": "Pune", "state": "MH", "pincode": "411001"},
    }
    assert customer.post("/api/v1/customers/register", json=registration).status_code == 201
    token = customer.post(
        "/api/v1/auth/login", json={"email": "journey@example.com", "password": "Secret123"}
    ).json()["access_token"]
    auth = {"Authorization": f"Bearer {token}"}
    me = customer.get("/api/v1/customers/me", headers=auth).json()

    # 2. buy a policy with the same token (policy-service trusts customer-service's JWT)
    year = datetime.now(UTC).year
    bought = policy.post(
        "/api/v1/policies",
        json={
            "vehicle": {
                "registration_number": "MH12JY0001",
                "vehicle_type": "PRIVATE_CAR",
                "make": "Tata",
                "model": "Nexon",
                "manufacture_year": year - 1,
                "engine_cc": 1199,
                "ex_showroom_price": "900000",
            },
            "coverage_type": "COMPREHENSIVE",
        },
        headers=auth,
    )
    assert bought.status_code == 201, bought.text
    policy_body = bought.json()
    assert policy_body["customer_id"] == me["id"]

    # 3. submit a claim; claim-service calls policy-service over HTTP with the forwarded token
    today = datetime.fromisoformat(policy_body["start_date"]).date()
    submitted = claim.post(
        "/api/v1/claims",
        json={
            "policy_id": policy_body["id"],
            "claim_type": "OWN_DAMAGE",
            "incident_date": today.isoformat(),
            "incident_location": "Baner Road, Pune",
            "description": "Side-swiped by a bus while turning; left doors dented.",
            "claimed_amount": "65000",
            "fir_number": "MH/PUN/2026/991",
        },
        headers=auth,
    )
    assert submitted.status_code == 201, submitted.text
    claim_body = submitted.json()
    assert claim_body["policy_number"] == policy_body["policy_number"]
    [submitted_event] = publishers["claim"].of_type("claim.submitted")
    assert submitted_event.data["customer_id"] == me["id"]

    # 4. another customer cannot claim against this policy: policy-service answers 404 to
    #    their forwarded token, so claim-service reports POLICY_NOT_FOUND.
    intruder, _ = create_access_token("intruder", Role.CUSTOMER, _jwt())
    stolen = claim.post(
        "/api/v1/claims",
        json={
            "policy_id": policy_body["id"],
            "claim_type": "GLASS",
            "incident_date": today.isoformat(),
            "incident_location": "Pune",
            "description": "Windshield cracked by a stone.",
            "claimed_amount": "8000",
        },
        headers={"Authorization": f"Bearer {intruder}"},
    )
    assert stolen.status_code == 422
    assert stolen.json()["error"]["code"] == "POLICY_NOT_FOUND"

    # 5. fraud-service and document-service events arrive; adjuster approves
    from insurance_common.events import Event

    claim_consumer(
        Event(
            event_type="fraud.assessed",
            producer="fraud-service",
            data={
                "claim_id": claim_body["id"],
                "risk_score": 0.12,
                "risk_level": "LOW",
                "requires_review": False,
                "category": "COLLISION",
                "severity": "MEDIUM",
                "source": "rules_fallback",
            },
        )
    )
    claim_consumer(
        Event(
            event_type="document.validated",
            producer="document-service",
            data={
                "document_id": "doc-1",
                "claim_id": claim_body["id"],
                "document_type": "FIR",
                "is_valid": True,
                "issues": [],
            },
        )
    )

    adjuster, _ = create_access_token("adj-1", Role.ADJUSTER, _jwt())
    adj = {"Authorization": f"Bearer {adjuster}"}
    for status in ("IN_REVIEW", "APPROVED"):
        response = claim.post(
            f"/api/v1/claims/{claim_body['id']}/transition", json={"to_status": status}, headers=adj
        )
        assert response.status_code == 200, response.text
    final = claim.get(f"/api/v1/claims/{claim_body['id']}", headers=auth).json()
    assert final["status"] == "APPROVED"
    assert final["approved_amount"] == "65000.00"


def test_claim_for_unknown_policy_is_refused(platform):
    """policy-service's real 404 is mapped to POLICY_NOT_FOUND by claim-service."""
    clients, _, _ = platform
    token, _ = create_access_token("cust-exp", Role.CUSTOMER, _jwt())
    auth = {"Authorization": f"Bearer {token}"}
    response = clients["claim"].post(
        "/api/v1/claims",
        json={
            "policy_id": "does-not-exist",
            "claim_type": "GLASS",
            "incident_date": (datetime.now(UTC).date() - timedelta(days=1)).isoformat(),
            "incident_location": "Pune",
            "description": "Windshield cracked by a stone.",
            "claimed_amount": "8000",
        },
        headers=auth,
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "POLICY_NOT_FOUND"


def _jwt():
    from insurance_common.auth import JWTSettings

    return JWTSettings(secret=SECRET)
