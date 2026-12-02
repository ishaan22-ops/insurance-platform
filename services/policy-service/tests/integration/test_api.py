from datetime import timedelta

import pytest

from app.domain import business_date
from insurance_common.auth import Role
from tests.support import quote_payload

pytestmark = pytest.mark.integration

BASE = "/api/v1/policies"


def payload(clock, **overrides) -> dict:
    """Vehicle two years old relative to the business clock, so results don't depend on the year."""
    year = business_date(clock.now).year
    vehicle = {"manufacture_year": year - 2, **overrides.pop("vehicle", {})}
    return quote_payload(vehicle=vehicle, **overrides)


def buy(client, headers, clock, subject="cust-1", **overrides):
    return client.post(BASE, json=payload(clock, **overrides), headers=headers(subject))


def test_ps_tc_10_purchase(client, headers, clock, publisher):
    quote = client.post(f"{BASE}/quote", json=payload(clock), headers=headers())
    assert quote.status_code == 200
    response = buy(client, headers, clock)
    assert response.status_code == 201
    body = response.json()
    assert response.headers["Location"] == f"{BASE}/{body['id']}"
    assert body["status"] == "ACTIVE"
    assert body["customer_id"] == "cust-1"
    assert body["premium"] == quote.json()["premium"]
    assert body["premium"]["total_premium"] == "21386.13"
    assert body["vehicle"]["registration_number"] == "MH12AB1234"
    assert len(body["terms"]) == 1
    assert len(publisher.of_type("policy.purchased")) == 1


def test_ps_tc_28_money_is_exact_two_dp_strings(client, headers, clock):
    body = buy(client, headers, clock, vehicle={"ex_showroom_price": "654321.99"}).json()
    fetched = client.get(f"{BASE}/{body['id']}", headers=headers()).json()
    assert fetched["vehicle"]["ex_showroom_price"] == "654321.99"
    for value in fetched["premium"].values():
        assert isinstance(value, int) or (
            isinstance(value, str) and value.count(".") == 1 and len(value.split(".")[1]) == 2
        )


def test_ps_tc_05_third_party_only(client, headers, clock):
    body = client.post(
        f"{BASE}/quote", json=payload(clock, coverage_type="THIRD_PARTY_ONLY"), headers=headers()
    ).json()
    assert body["premium"]["idv"] == "0.00"
    assert body["premium"]["total_premium"] == "4030.88"


def test_ps_tc_07_vehicle_too_old(client, headers, clock):
    year = business_date(clock.now).year
    response = client.post(
        f"{BASE}/quote",
        json=payload(clock, vehicle={"manufacture_year": year - 16}),
        headers=headers(),
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VEHICLE_AGE_NOT_INSURABLE"


def test_ps_tc_08_invalid_start_date(client, headers, clock):
    past = (business_date(clock.now) - timedelta(days=1)).isoformat()
    response = client.post(f"{BASE}/quote", json=payload(clock, start_date=past), headers=headers())
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_START_DATE"


@pytest.mark.parametrize(
    "vehicle",
    [
        {"registration_number": "NOTAPLATE"},
        {"engine_cc": 49},
        {"ex_showroom_price": "29999"},
        {"ex_showroom_price": "500000.123"},
        {"vehicle_type": "TRUCK"},
    ],
)
def test_ps_tc_09_vehicle_validation(client, headers, clock, vehicle):
    response = client.post(f"{BASE}/quote", json=payload(clock, vehicle=vehicle), headers=headers())
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_ps_tc_11_duplicate_vehicle_conflict(client, headers, clock):
    assert buy(client, headers, clock).status_code == 201
    response = buy(
        client, headers, clock, subject="cust-2", vehicle={"registration_number": "mh-12-ab-1234"}
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "VEHICLE_ALREADY_INSURED"


@pytest.mark.parametrize("role", [Role.ADJUSTER, Role.ADMIN, Role.SYSTEM])
def test_ps_tc_13_staff_cannot_quote_or_buy(client, headers, clock, role):
    for path in (f"{BASE}/quote", BASE):
        response = client.post(path, json=payload(clock), headers=headers("staff", role))
        assert response.status_code == 403


def test_requires_token(client, clock):
    assert client.post(f"{BASE}/quote", json=payload(clock)).status_code == 401
    assert client.get(BASE).status_code == 401


def test_ps_tc_14_list_own_with_effective_status(client, headers, clock):
    first = buy(client, headers, clock).json()
    clock.advance(days=366)  # first policy now expired
    second = buy(client, headers, clock, vehicle={"registration_number": "KA01AB0001"}).json()
    buy(client, headers, clock, subject="cust-2", vehicle={"registration_number": "DL3C1234"})

    all_mine = client.get(BASE, headers=headers()).json()["items"]
    assert [p["id"] for p in all_mine] == [second["id"], first["id"]]  # newest first

    active = client.get(f"{BASE}?status=ACTIVE", headers=headers()).json()["items"]
    expired = client.get(f"{BASE}?status=EXPIRED", headers=headers()).json()["items"]
    assert [p["id"] for p in active] == [second["id"]]
    assert [p["id"] for p in expired] == [first["id"]]
    assert expired[0]["status"] == "EXPIRED"

    # customer_id filter is ignored for customers
    spoof = client.get(f"{BASE}?customer_id=cust-2", headers=headers()).json()["items"]
    assert {p["customer_id"] for p in spoof} == {"cust-1"}


def test_list_rejects_unknown_status(client, headers):
    assert client.get(f"{BASE}?status=PENDING", headers=headers()).status_code == 422


def test_ps_tc_15_expired_on_read(client, headers, clock):
    policy = buy(client, headers, clock).json()
    clock.advance(days=366)
    assert client.get(f"{BASE}/{policy['id']}", headers=headers()).json()["status"] == "EXPIRED"


def test_ps_tc_16_other_customer_404(client, headers, clock):
    policy = buy(client, headers, clock).json()
    other = headers("cust-2")
    assert client.get(f"{BASE}/{policy['id']}", headers=other).status_code == 404
    assert (
        client.post(
            f"{BASE}/{policy['id']}/cancel", json={"reason": "mine"}, headers=other
        ).status_code
        == 404
    )
    response = client.post(f"{BASE}/{policy['id']}/renew", headers=other)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "POLICY_NOT_FOUND"


@pytest.mark.parametrize("role", [Role.ADJUSTER, Role.ADMIN, Role.SYSTEM])
def test_ps_tc_17_staff_read_any(client, headers, clock, role):
    policy = buy(client, headers, clock).json()
    buy(client, headers, clock, subject="cust-2", vehicle={"registration_number": "DL3C1234"})
    staff = headers("staff", role)
    assert client.get(f"{BASE}/{policy['id']}", headers=staff).status_code == 200
    everyone = client.get(BASE, headers=staff).json()["items"]
    assert {p["customer_id"] for p in everyone} == {"cust-1", "cust-2"}
    filtered = client.get(f"{BASE}?customer_id=cust-2", headers=staff).json()["items"]
    assert {p["customer_id"] for p in filtered} == {"cust-2"}


def test_ps_tc_18_cancel(client, headers, clock, publisher):
    policy = buy(client, headers, clock).json()
    missing_reason = client.post(
        f"{BASE}/{policy['id']}/cancel", json={"reason": "  "}, headers=headers()
    )
    assert missing_reason.status_code == 422
    response = client.post(
        f"{BASE}/{policy['id']}/cancel", json={"reason": "Vehicle sold"}, headers=headers()
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "CANCELLED"
    assert body["cancellation_reason"] == "Vehicle sold"
    assert body["cancelled_at"] is not None
    assert len(publisher.of_type("policy.cancelled")) == 1


def test_ps_tc_26_admin_cancel_adjuster_forbidden(client, headers, clock):
    policy = buy(client, headers, clock).json()
    url = f"{BASE}/{policy['id']}/cancel"
    assert (
        client.post(
            url, json={"reason": "x" * 5}, headers=headers("adj", Role.ADJUSTER)
        ).status_code
        == 403
    )
    assert (
        client.post(
            url, json={"reason": "Fraud found"}, headers=headers("adm", Role.ADMIN)
        ).status_code
        == 200
    )


def test_ps_tc_20_renew_cancelled(client, headers, clock):
    policy = buy(client, headers, clock).json()
    client.post(f"{BASE}/{policy['id']}/cancel", json={"reason": "Vehicle sold"}, headers=headers())
    response = client.post(f"{BASE}/{policy['id']}/renew", headers=headers())
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "POLICY_CANCELLED_NOT_RENEWABLE"


def test_ps_tc_21_renew_active_in_window(client, headers, clock, publisher):
    policy = buy(client, headers, clock).json()
    clock.advance(days=350)
    response = client.post(f"{BASE}/{policy['id']}/renew", headers=headers())
    assert response.status_code == 200
    body = response.json()
    assert [t["term_number"] for t in body["terms"]] == [1, 2]
    assert body["start_date"] == body["terms"][1]["start_date"]
    assert len(publisher.of_type("policy.renewed")) == 1


def test_ps_tc_29_health(client):
    assert client.get("/health").json() == {"status": "ok", "service": "policy-service"}


def test_ps_tc_24_renew_expired_blocked_when_vehicle_insured_elsewhere(client, headers, clock):
    policy = buy(client, headers, clock).json()
    clock.advance(days=370)  # expired, inside 90-day grace
    assert buy(client, headers, clock, subject="cust-2").status_code == 201
    response = client.post(f"{BASE}/{policy['id']}/renew", headers=headers())
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "VEHICLE_ALREADY_INSURED"


def test_ps_tc_23_renew_expired_over_http(client, headers, clock):
    policy = buy(client, headers, clock).json()
    clock.advance(days=370)
    body = client.post(f"{BASE}/{policy['id']}/renew", headers=headers()).json()
    assert body["status"] == "ACTIVE"
    assert body["start_date"] == business_date(clock.now).isoformat()


def test_list_cancelled_filter(client, headers, clock):
    policy = buy(client, headers, clock).json()
    buy(client, headers, clock, vehicle={"registration_number": "KA01AB0001"})
    client.post(f"{BASE}/{policy['id']}/cancel", json={"reason": "Vehicle sold"}, headers=headers())
    items = client.get(f"{BASE}?status=CANCELLED", headers=headers()).json()["items"]
    assert [p["id"] for p in items] == [policy["id"]]
