import pytest

from app.consumer import ROUTING_KEYS
from insurance_common.auth import Role

pytestmark = pytest.mark.integration

URL = "/api/v1/notifications"


def welcome(deliver, customer="cust-1"):
    deliver("customer.registered", {"customer_id": customer, "full_name": "Asha"})


def test_ns_tc_06_inbox_listing(client, headers, deliver):
    welcome(deliver)
    deliver(
        "claim.submitted",
        {"claim_id": "c1", "claim_number": "CLM-2026-000001", "customer_id": "cust-1"},
    )
    welcome(deliver, "cust-2")
    body = client.get(URL, headers=headers()).json()
    assert [n["category"] for n in body["items"]] == ["claim.submitted", "customer.registered"]
    assert body["unread_count"] == 2
    assert client.get(f"{URL}?limit=1", headers=headers()).json()["items"][0]["category"] == (
        "claim.submitted"
    )
    for bad in ("limit=0", "limit=101"):
        assert client.get(f"{URL}?{bad}", headers=headers()).status_code == 422


def test_ns_tc_07_mark_read(client, headers, deliver):
    welcome(deliver)
    [n] = client.get(URL, headers=headers()).json()["items"]
    assert client.post(f"{URL}/{n['id']}/read", headers=headers("cust-2")).status_code == 404
    first = client.post(f"{URL}/{n['id']}/read", headers=headers()).json()
    second = client.post(f"{URL}/{n['id']}/read", headers=headers()).json()
    assert first["read"] is True and first["read_at"] == second["read_at"]
    unread = client.get(f"{URL}?unread_only=true", headers=headers()).json()
    assert (unread["items"], unread["unread_count"]) == ([], 0)
    missing = client.post(f"{URL}/nope/read", headers=headers())
    assert missing.json()["error"]["code"] == "NOTIFICATION_NOT_FOUND"


def test_ns_tc_08_staff_queue(client, headers, deliver):
    deliver(
        "fraud.assessed",
        {"claim_id": "c9", "risk_score": 0.9, "risk_level": "HIGH", "requires_review": True},
    )
    for role in (Role.ADJUSTER, Role.ADMIN):
        items = client.get(URL, headers=headers("staff", role)).json()["items"]
        assert [n["category"] for n in items] == ["fraud.assessed"]
    assert client.get(URL, headers=headers("svc", Role.SYSTEM)).status_code == 403
    assert client.get(URL, headers=headers()).json()["items"] == []
    assert client.get(URL).status_code == 401


def test_routing_keys_cover_consumed_events():
    assert set(ROUTING_KEYS) == {
        "customer.registered",
        "policy.purchased",
        "policy.cancelled",
        "policy.renewed",
        "claim.submitted",
        "claim.status_changed",
        "fraud.assessed",
    }


def test_ns_tc_10_health(client):
    assert client.get("/health").json() == {"status": "ok", "service": "notification-service"}
