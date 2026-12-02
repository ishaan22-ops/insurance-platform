import json
import logging
from datetime import timedelta

import pytest

from insurance_common.auth import JWTSettings, Role, create_access_token
from insurance_common.logging import JsonFormatter
from tests.support import registration_payload

pytestmark = pytest.mark.integration

REGISTER = "/api/v1/customers/register"
LOGIN = "/api/v1/auth/login"
ME = "/api/v1/customers/me"


def login(client, email="asha.rao@example.com", password="Secret123"):
    return client.post(LOGIN, json={"email": email, "password": password})


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def staff_token(settings, role=Role.ADJUSTER, subject="staff-1") -> str:
    token, _ = create_access_token(subject, role, settings.jwt)
    return token


# --- registration --------------------------------------------------------------------


def test_cs_tc_01_register_success(client):
    response = client.post(REGISTER, json=registration_payload())
    assert response.status_code == 201
    body = response.json()
    assert response.headers["Location"] == f"/api/v1/customers/{body['id']}"
    assert body["email"] == "asha.rao@example.com"
    assert body["phone"] == "+919876543210"
    assert body["role"] == "CUSTOMER"
    assert body["address"]["pincode"] == "411001"
    assert not {"password", "password_hash", "failed_login_attempts"} & body.keys()


def test_cs_tc_02_register_publishes_event(client, publisher):
    body = client.post(REGISTER, json=registration_payload()).json()
    [event] = publisher.of_type("customer.registered")
    assert event.data == {"customer_id": body["id"], "full_name": "Asha Rao"}


def test_cs_tc_03_duplicate_email_conflict(client, registered, publisher):
    response = client.post(REGISTER, json=registration_payload(email="ASHA.RAO@EXAMPLE.COM"))
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "EMAIL_ALREADY_REGISTERED"
    assert len(publisher.events) == 1


def test_cs_tc_05_underage_rejected(client, clock):
    today = clock.now.date()
    dob = today.replace(year=today.year - 18) + timedelta(days=1)
    response = client.post(REGISTER, json=registration_payload(date_of_birth=dob.isoformat()))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "AGE_REQUIREMENT_NOT_MET"


def test_weak_password_rejected(client):
    response = client.post(REGISTER, json=registration_payload(password="password"))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "WEAK_PASSWORD"


def test_cs_tc_09_invalid_phone_rejected(client):
    response = client.post(REGISTER, json=registration_payload(phone="5876543210"))
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert error["details"][0]["field"] == "phone"


@pytest.mark.parametrize(
    ("override", "field"),
    [
        ({"email": "not-an-email"}, "email"),
        ({"driving_licence_number": "XX12"}, "driving_licence_number"),
        (
            {"address": {"line1": "a", "city": "b", "state": "c", "pincode": "011001"}},
            "address.pincode",
        ),
        ({"full_name": " A "}, "full_name"),
    ],
)
def test_cs_tc_10_invalid_fields_rejected(client, override, field):
    response = client.post(REGISTER, json=registration_payload(**override))
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert field in [d["field"] for d in error["details"]]


def test_cs_tc_11_role_field_rejected(client):
    response = client.post(REGISTER, json=registration_payload(role="ADMIN"))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert login(client).status_code == 401  # nothing was created


def test_validation_errors_do_not_echo_input(client):
    response = client.post(REGISTER, json=registration_payload(phone="5876543210", password=1))
    assert "5876543210" not in response.text


# --- login ---------------------------------------------------------------------------


def test_cs_tc_12_login_success(client, registered):
    response = login(client)
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 1800
    assert body["role"] == "CUSTOMER"


def test_cs_tc_13_login_failures_are_indistinguishable(client, registered):
    wrong_password = login(client, password="WrongPass1")
    unknown_email = login(client, email="nobody@example.com")
    for response in (wrong_password, unknown_email):
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"
    strip = lambda r: {k: v for k, v in r.json()["error"].items() if k != "correlation_id"}
    assert strip(wrong_password) == strip(unknown_email)
    assert strip(wrong_password)["code"] == "INVALID_CREDENTIALS"


def test_login_lockout_over_http(client, registered):
    for _ in range(5):
        login(client, password="WrongPass1")
    assert login(client).status_code == 401


# --- profile -------------------------------------------------------------------------


def test_cs_tc_17_get_me(client, registered, auth):
    response = client.get(ME, headers=auth)
    assert response.status_code == 200
    assert response.json()["id"] == registered["id"]


@pytest.mark.parametrize("case", ["missing", "garbage", "tampered", "expired", "wrong_audience"])
def test_cs_tc_18_bad_tokens_rejected(client, settings, registered, token, clock, case):
    headers = {
        "missing": {},
        "garbage": bearer("not.a.jwt"),
        "tampered": bearer(token[:-4] + ("AAAA" if not token.endswith("AAAA") else "BBBB")),
        "expired": bearer(
            create_access_token(
                registered["id"], Role.CUSTOMER, settings.jwt, now=clock.now - timedelta(minutes=31)
            )[0]
        ),
        "wrong_audience": bearer(
            create_access_token(
                registered["id"],
                Role.CUSTOMER,
                JWTSettings(secret=settings.jwt_secret, audience="other-api"),
            )[0]
        ),
    }[case]
    response = client.get(ME, headers=headers)
    assert response.status_code == 401
    assert response.json()["error"]["code"] in {"AUTHENTICATION_REQUIRED", "INVALID_TOKEN"}


def test_cs_tc_19_patch_me(client, auth, publisher):
    response = client.patch(
        ME,
        headers=auth,
        json={
            "phone": "+91 91234-56789",
            "address": {"line1": "1 New St", "city": "Mumbai", "state": "MH", "pincode": "400001"},
        },
    )
    assert response.status_code == 200
    assert response.json()["phone"] == "+919123456789"
    assert response.json()["address"]["city"] == "Mumbai"
    [event] = publisher.of_type("customer.updated")
    assert event.data["changed_fields"] == ["address", "phone"]


@pytest.mark.parametrize(
    "body", [{"email": "new@example.com"}, {"date_of_birth": "1991-01-01"}, {"role": "ADMIN"}]
)
def test_cs_tc_20_immutable_fields_rejected(client, auth, body):
    response = client.patch(ME, headers=auth, json=body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    me = client.get(ME, headers=auth).json()
    assert me["email"] == "asha.rao@example.com"
    assert me["date_of_birth"] == "1990-04-15"


@pytest.mark.parametrize("body", [{}, {"full_name": "Asha Rao"}])
def test_cs_tc_21_no_changes_rejected(client, auth, body):
    response = client.patch(ME, headers=auth, json=body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "NO_FIELDS_TO_UPDATE"


def test_null_for_required_field_rejected(client, auth):
    response = client.patch(ME, headers=auth, json={"phone": None})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_cs_tc_22_customer_cannot_read_other_customer(client, auth):
    other = client.post(
        REGISTER, json=registration_payload(email="other@example.com", phone="9123456780")
    ).json()
    response = client.get(f"/api/v1/customers/{other['id']}", headers=auth)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "CUSTOMER_NOT_FOUND"


def test_customer_can_read_self_by_id(client, registered, auth):
    response = client.get(f"/api/v1/customers/{registered['id']}", headers=auth)
    assert response.status_code == 200


def test_cs_tc_23_adjuster_can_read_any_customer(client, settings, registered):
    response = client.get(
        f"/api/v1/customers/{registered['id']}", headers=bearer(staff_token(settings))
    )
    assert response.status_code == 200
    assert response.json()["email"] == "asha.rao@example.com"


def test_unknown_customer_id_for_adjuster_is_404(client, settings):
    response = client.get("/api/v1/customers/does-not-exist", headers=bearer(staff_token(settings)))
    assert response.status_code == 404


def test_me_for_deleted_account_is_404(client, settings):
    token = staff_token(settings, role=Role.CUSTOMER, subject="ghost")
    assert client.get(ME, headers=bearer(token)).status_code == 404


# --- cross-cutting -------------------------------------------------------------------


def test_cs_tc_24_correlation_id(client):
    echoed = client.get("/health", headers={"X-Correlation-ID": "abc-123"})
    assert echoed.headers["X-Correlation-ID"] == "abc-123"
    generated = client.get("/health")
    assert len(generated.headers["X-Correlation-ID"]) == 36
    unsafe = client.get("/health", headers={"X-Correlation-ID": 'evil" injected'})
    assert unsafe.headers["X-Correlation-ID"] != 'evil" injected'


def test_error_envelope_carries_correlation_id(client):
    response = client.get(ME, headers={"X-Correlation-ID": "corr-1"})
    assert response.json()["error"]["correlation_id"] == "corr-1"


def test_cs_tc_25_logs_contain_no_secrets_or_email(client, caplog):
    caplog.set_level(logging.DEBUG)
    client.post(REGISTER, json=registration_payload())
    login(client)
    login(client, password="WrongPass1")
    formatter = JsonFormatter("customer-service")
    output = "\n".join(formatter.format(r) for r in caplog.records)
    assert output  # logs were produced
    for secret in ("Secret123", "WrongPass1", "asha.rao@example.com", "9876543210", "1990-04-15"):
        assert secret not in output
    for line in output.splitlines():
        record = json.loads(line)
        assert {"timestamp", "level", "service", "message", "correlation_id"} <= record.keys()


def test_cs_tc_27_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "customer-service"}


def test_unknown_route_uses_error_envelope(client):
    response = client.get("/nope")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"
