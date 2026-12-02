"""Unit tests for shared/insurance_common (auth, events, logging, errors)."""

import json
import logging
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from insurance_common.auth import (
    JWTSettings,
    Principal,
    Role,
    create_access_token,
    decode_access_token,
    require_roles,
)
from insurance_common.errors import (
    AuthenticationError,
    BusinessRuleViolation,
    register_exception_handlers,
)
from insurance_common.events import (
    Event,
    InMemoryPublisher,
    RabbitMQPublisher,
    decode_event,
    publish_safely,
)
from insurance_common.logging import (
    JsonFormatter,
    RequestContextMiddleware,
    mask_email,
    set_correlation_id,
)

pytestmark = pytest.mark.unit

JWT = JWTSettings(secret="shared-lib-test-secret-of-32-bytes!!")


# --- auth ----------------------------------------------------------------------------


def test_token_round_trip():
    token, expires_in = create_access_token("user-1", Role.ADJUSTER, JWT)
    assert expires_in == 1800
    assert decode_access_token(token, JWT) == Principal("user-1", Role.ADJUSTER)


def test_expired_token_rejected():
    token, _ = create_access_token(
        "u", Role.CUSTOMER, JWT, now=datetime.now(UTC) - timedelta(hours=1)
    )
    with pytest.raises(AuthenticationError) as exc:
        decode_access_token(token, JWT)
    assert exc.value.code == "INVALID_TOKEN"


@pytest.mark.parametrize(
    "other",
    [
        JWTSettings(secret="another-secret-also-32-bytes-long!!"),
        JWTSettings(secret=JWT.secret, issuer="someone-else"),
        JWTSettings(secret=JWT.secret, audience="other-api"),
    ],
    ids=["secret", "issuer", "audience"],
)
def test_token_from_other_issuer_rejected(other):
    token, _ = create_access_token("u", Role.CUSTOMER, other)
    with pytest.raises(AuthenticationError):
        decode_access_token(token, JWT)


def test_unknown_role_rejected():
    import jwt

    token = jwt.encode(
        {
            "sub": "u",
            "role": "GOD",
            "iss": JWT.issuer,
            "aud": JWT.audience,
            "exp": datetime.now(UTC) + timedelta(minutes=5),
        },
        JWT.secret,
    )
    with pytest.raises(AuthenticationError):
        decode_access_token(token, JWT)


def test_staff_roles():
    assert Principal("a", Role.ADJUSTER).is_staff()
    assert not Principal("c", Role.CUSTOMER).is_staff()


@pytest.fixture
def guarded_client():
    app = FastAPI()
    app.state.jwt_settings = JWT
    register_exception_handlers(app)

    @app.get("/adjusters-only")
    def adjusters_only(p: Principal = Depends(require_roles(Role.ADJUSTER, Role.ADMIN))):
        return {"sub": p.subject}

    @app.get("/rule")
    def rule():
        raise BusinessRuleViolation("nope", "SOME_RULE")

    @app.get("/boom")
    def boom():
        raise RuntimeError("secret internals")

    return TestClient(app, raise_server_exceptions=False)


def bearer(role: Role) -> dict:
    return {"Authorization": f"Bearer {create_access_token('x', role, JWT)[0]}"}


def test_require_roles(guarded_client):
    assert guarded_client.get("/adjusters-only", headers=bearer(Role.ADJUSTER)).status_code == 200
    forbidden = guarded_client.get("/adjusters-only", headers=bearer(Role.CUSTOMER))
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "FORBIDDEN"
    assert guarded_client.get("/adjusters-only").status_code == 401


def test_domain_error_mapped_to_envelope(guarded_client):
    response = guarded_client.get("/rule")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "SOME_RULE"


def test_unhandled_error_hides_internals(guarded_client, caplog):
    response = guarded_client.get("/boom")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "secret internals" not in response.text
    assert any(r.exc_info for r in caplog.records if r.message == "unhandled error")


# --- events --------------------------------------------------------------------------


def test_event_envelope_defaults_and_round_trip():
    set_correlation_id("corr-42")
    try:
        event = Event(
            event_type="claim.submitted", producer="claim-service", data={"claim_id": "c"}
        )
    finally:
        set_correlation_id(None)
    assert event.correlation_id == "corr-42"
    assert event.version == 1
    assert decode_event(event.model_dump_json().encode()) == event


def test_publish_safely_swallows_and_logs_failures(caplog):
    class Broken:
        def publish(self, event):
            raise ConnectionError("down")

    event = Event(event_type="x.happened", producer="p", data={})
    assert publish_safely(Broken(), event) is False
    assert any(r.message == "event publish failed" for r in caplog.records)
    memory = InMemoryPublisher()
    assert publish_safely(memory, event) is True
    assert memory.of_type("x.happened") == [event]


def test_rabbitmq_publisher_unreachable_broker_raises():
    publisher = RabbitMQPublisher("amqp://guest:guest@127.0.0.1:1/")
    with pytest.raises(Exception):  # noqa: B017 - any connection error is acceptable here
        publisher.publish(Event(event_type="x.y", producer="p", data={}))


# --- logging -------------------------------------------------------------------------


def test_json_formatter_fields_and_extras():
    record = logging.LogRecord("svc.mod", logging.INFO, __file__, 1, "hello %s", ("world",), None)
    record.claim_id = "c-1"
    payload = json.loads(JsonFormatter("claim-service").format(record))
    assert payload["message"] == "hello world"
    assert payload["service"] == "claim-service"
    assert payload["claim_id"] == "c-1"
    assert {"timestamp", "level", "logger", "correlation_id"} <= payload.keys()


def test_json_formatter_includes_exception():
    try:
        raise ValueError("bad")
    except ValueError:
        import sys

        record = logging.LogRecord("x", logging.ERROR, __file__, 1, "failed", (), sys.exc_info())
    payload = json.loads(JsonFormatter("s").format(record))
    assert "ValueError: bad" in payload["exception"]


def test_mask_email():
    assert mask_email("john.doe@example.com") == "j***@example.com"
    assert mask_email("not-an-email") == "***"


def test_middleware_passes_non_http_scopes():
    seen = []

    async def inner(scope, receive, send):
        seen.append(scope["type"])

    import asyncio

    asyncio.run(RequestContextMiddleware(inner)({"type": "lifespan"}, None, None))
    assert seen == ["lifespan"]
