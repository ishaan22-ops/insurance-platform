from datetime import timedelta

import pytest

from app.consumer import ROUTING_KEYS, make_handler
from insurance_common.auth import Role
from insurance_common.events import Event, Outcome, process_message
from tests.support import document_event_data, fraud_event_data, submission

pytestmark = pytest.mark.integration

BASE = "/api/v1/claims"


def payload(clock, **overrides):
    incident = (clock.now.date() - timedelta(days=2)).isoformat()
    return submission(incident_date=incident, **overrides)


def submit(client, headers, clock, subject="cust-1", **overrides):
    return client.post(BASE, json=payload(clock, **overrides), headers=headers(subject))


def deliver(client, event_type: str, data: dict, event_id: str | None = None) -> None:
    """Runs an event through the real consumer path (decode → handler → SQL)."""
    state = client.app.state
    handle = make_handler(state.settings, state.publisher, state.session_factory)
    kwargs = {"event_id": event_id} if event_id else {}
    body = (
        Event(event_type=event_type, producer="test", data=data, **kwargs)
        .model_dump_json()
        .encode()
    )
    assert process_message(handle, body, attempt=1) == Outcome.ACK


def transition(client, headers, claim_id, to_status, **extra):
    return client.post(
        f"{BASE}/{claim_id}/transition",
        json={"to_status": to_status, **extra},
        headers=headers("adj-1", Role.ADJUSTER),
    )


def test_cl_tc_01_submit_over_http(client, headers, http_clock, publisher, policies):
    response = submit(client, headers, http_clock)
    assert response.status_code == 201
    body = response.json()
    assert response.headers["Location"] == f"{BASE}/{body['id']}"
    assert body["status"] == "SUBMITTED"
    assert body["claimed_amount"] == "45000.00"
    assert body["fraud"] is None  # BR-CLM-18: hidden from customers
    assert body["classification"] is None
    # the caller's own token was forwarded to policy-service
    assert policies.calls[0][1] == headers()["Authorization"].removeprefix("Bearer ")
    assert len(publisher.of_type("claim.submitted")) == 1


def test_cl_tc_03_foreign_policy_rejected(client, headers, http_clock):
    response = submit(client, headers, http_clock, policy_id="pol-2")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "POLICY_NOT_FOUND"


def test_policy_id_format_validated(client, headers, http_clock):
    response = submit(client, headers, http_clock, policy_id="../admin")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_cl_tc_10_duplicate_over_http(client, headers, http_clock):
    assert submit(client, headers, http_clock).status_code == 201
    response = submit(client, headers, http_clock)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "DUPLICATE_CLAIM"


def test_cl_tc_11_policy_service_down(client, headers, http_clock, policies):
    policies.unavailable = True
    response = submit(client, headers, http_clock)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "POLICY_SERVICE_UNAVAILABLE"
    assert client.get(BASE, headers=headers()).json()["items"] == []


@pytest.mark.parametrize("role", [Role.ADJUSTER, Role.ADMIN, Role.SYSTEM])
def test_only_customers_submit(client, headers, http_clock, role):
    response = client.post(BASE, json=payload(http_clock), headers=headers("staff", role))
    assert response.status_code == 403


def test_cl_tc_14_visibility_and_filters(client, headers, http_clock):
    mine = submit(client, headers, http_clock).json()
    theirs = submit(client, headers, http_clock, subject="cust-2", policy_id="pol-2").json()

    listed = client.get(BASE, headers=headers()).json()["items"]
    assert [c["id"] for c in listed] == [mine["id"]]
    assert client.get(f"{BASE}/{theirs['id']}", headers=headers()).status_code == 404
    assert client.get(f"{BASE}/{theirs['id']}/history", headers=headers()).status_code == 404

    staff = headers("adj-1", Role.ADJUSTER)
    assert {c["id"] for c in client.get(BASE, headers=staff).json()["items"]} == {
        mine["id"],
        theirs["id"],
    }
    transition(client, headers, theirs["id"], "IN_REVIEW")
    in_review = client.get(f"{BASE}?status=IN_REVIEW", headers=staff).json()["items"]
    assert [c["id"] for c in in_review] == [theirs["id"]]
    assert client.get(f"{BASE}?status=NOPE", headers=staff).status_code == 422


def test_cl_tc_15_history_endpoint(client, headers, http_clock):
    claim = submit(client, headers, http_clock).json()
    transition(client, headers, claim["id"], "IN_REVIEW")
    transition(client, headers, claim["id"], "REJECTED", reason="Damage pre-dates policy")
    items = client.get(f"{BASE}/{claim['id']}/history", headers=headers()).json()["items"]
    assert [(i["from_status"], i["to_status"], i["actor_role"]) for i in items] == [
        (None, "SUBMITTED", "CUSTOMER"),
        ("SUBMITTED", "IN_REVIEW", "ADJUSTER"),
        ("IN_REVIEW", "REJECTED", "ADJUSTER"),
    ]
    assert items[-1]["reason"] == "Damage pre-dates policy"


def test_cl_tc_17_reject_without_reason_over_http(client, headers, http_clock):
    claim = submit(client, headers, http_clock).json()
    response = transition(client, headers, claim["id"], "REJECTED")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "REASON_REQUIRED"


def test_cl_tc_19_full_review_flow_with_events(client, headers, http_clock, publisher):
    """Submit, high-risk fraud.assessed, blocked, review cleared, FIR doc, approve, close."""
    claim = submit(
        client, headers, http_clock, claimed_amount="80000", fir_number="MH/PUN/77"
    ).json()
    cid = claim["id"]
    deliver(client, "fraud.assessed", fraud_event_data(cid, score=0.82))
    body = client.get(f"{BASE}/{cid}", headers=headers("adj-1", Role.ADJUSTER)).json()
    assert body["fraud"]["review_status"] == "PENDING"
    assert body["fraud"]["assessed"] is True
    assert body["classification"] == {"category": "COLLISION", "severity": "LOW"}

    assert transition(client, headers, cid, "IN_REVIEW").status_code == 200
    blocked = transition(client, headers, cid, "APPROVED")
    assert blocked.json()["error"]["code"] == "FRAUD_REVIEW_REQUIRED"

    review = client.post(
        f"{BASE}/{cid}/fraud-review",
        json={"outcome": "CLEARED", "notes": "Garage and police verified"},
        headers=headers("adj-1", Role.ADJUSTER),
    )
    assert review.status_code == 200
    assert review.json()["fraud"]["review_status"] == "CLEARED"
    assert (
        transition(client, headers, cid, "APPROVED").json()["error"]["code"]
        == "FIR_DOCUMENT_REQUIRED"
    )

    deliver(client, "document.validated", document_event_data(cid, "doc-fir", "FIR"))
    approved = transition(client, headers, cid, "APPROVED", approved_amount="75000.00")
    assert approved.status_code == 200
    assert approved.json()["approved_amount"] == "75000.00"
    assert approved.json()["documents"][0]["document_type"] == "FIR"
    assert transition(client, headers, cid, "CLOSED").json()["status"] == "CLOSED"
    assert [e.data["to_status"] for e in publisher.of_type("claim.status_changed")] == [
        "IN_REVIEW",
        "APPROVED",
        "CLOSED",
    ]


def test_cl_tc_23_customer_cannot_adjust(client, headers, http_clock):
    claim = submit(client, headers, http_clock).json()
    assert (
        client.post(
            f"{BASE}/{claim['id']}/transition", json={"to_status": "IN_REVIEW"}, headers=headers()
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"{BASE}/{claim['id']}/fraud-review",
            json={"outcome": "CLEARED", "notes": "ok!"},
            headers=headers(),
        ).status_code
        == 403
    )


def test_cl_tc_26_duplicate_event_over_sql(client, headers, http_clock):
    claim = submit(client, headers, http_clock).json()
    deliver(
        client,
        "document.validated",
        document_event_data(claim["id"], "d1", "FIR"),
        event_id="evt-1",
    )
    deliver(
        client,
        "document.validated",
        document_event_data(claim["id"], "d1", "FIR", is_valid=False),
        event_id="evt-1",
    )
    docs = client.get(f"{BASE}/{claim['id']}", headers=headers()).json()["documents"]
    assert [d["is_valid"] for d in docs] == [True]


def test_consumer_retries_then_dead_letters_bad_payloads(client):
    state = client.app.state
    handle = make_handler(state.settings, state.publisher, state.session_factory)
    body = (
        Event(event_type="fraud.assessed", producer="t", data={"claim_id": "x"})
        .model_dump_json()
        .encode()
    )
    assert process_message(handle, body, attempt=1) == Outcome.RETRY
    assert process_message(handle, body, attempt=3) == Outcome.DEAD_LETTER
    assert process_message(handle, b"not json", attempt=1) == Outcome.DEAD_LETTER
    assert set(ROUTING_KEYS) == {"fraud.assessed", "document.validated"}


def test_cl_tc_30_health(client):
    assert client.get("/health").json() == {"status": "ok", "service": "claim-service"}


def test_cl_tc_31_fraud_data_visible_to_staff_only(client, headers, http_clock):
    claim = submit(client, headers, http_clock).json()
    deliver(client, "fraud.assessed", fraud_event_data(claim["id"], score=0.9))
    mine = client.get(f"{BASE}/{claim['id']}", headers=headers()).json()
    assert (mine["fraud"], mine["classification"]) == (None, None)
    listed = client.get(BASE, headers=headers()).json()["items"][0]
    assert listed["fraud"] is None
    staff = client.get(f"{BASE}/{claim['id']}", headers=headers("adj-1", Role.ADJUSTER)).json()
    assert staff["fraud"]["risk_score"] == 0.9
    assert staff["classification"]["category"] == "COLLISION"
