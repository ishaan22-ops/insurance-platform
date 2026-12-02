"""NS-TC-01..05, 09: event handling over an in-memory store."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models import Base
from app.repository import SqlNotificationRepository
from app.service import NotificationService
from insurance_common.auth import Principal, Role
from insurance_common.events import Event

pytestmark = pytest.mark.unit

CUSTOMER = Principal("cust-1", Role.CUSTOMER)
ADJUSTER = Principal("adj-1", Role.ADJUSTER)


@pytest.fixture
def service():
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    ticks = iter(datetime(2026, 12, 1, tzinfo=UTC) + timedelta(seconds=i) for i in range(10_000))
    with sessionmaker(bind=engine, expire_on_commit=False)() as session:
        yield NotificationService(SqlNotificationRepository(session), lambda: next(ticks))
    engine.dispose()


def send(service, event_type, data, event_id=None):
    extra = {"event_id": event_id} if event_id else {}
    service.handle_event(Event(event_type=event_type, producer="t", data=data, **extra))


def inbox(service, principal=CUSTOMER):
    return service.inbox(principal, unread_only=False, limit=100)[0]


CLAIM = {"claim_id": "clm-1", "claim_number": "CLM-2026-000042", "customer_id": "cust-1"}


@pytest.mark.parametrize(
    ("event_type", "data", "title", "body_part"),
    [
        (
            "customer.registered",
            {"customer_id": "cust-1", "full_name": "Asha Rao"},
            "Welcome to the platform",
            "Hi Asha Rao",
        ),
        (
            "policy.purchased",
            {
                "policy_id": "p1",
                "customer_id": "cust-1",
                "policy_number": "MOT-2026-000001",
                "start_date": "2026-12-01",
                "end_date": "2027-11-30",
                "premium": "21386.13",
            },
            "Policy MOT-2026-000001 is active",
            "from 1 Dec 2026 to 30 Nov 2027. Premium paid: Rs 21,386.13.",
        ),
        (
            "policy.cancelled",
            {"policy_id": "p1", "customer_id": "cust-1", "reason": "Vehicle sold"},
            "Policy cancelled",
            "Reason: Vehicle sold",
        ),
        (
            "policy.renewed",
            {
                "policy_id": "p1",
                "customer_id": "cust-1",
                "new_start_date": "2027-12-01",
                "new_end_date": "2028-11-30",
            },
            "Policy renewed",
            "from 1 Dec 2027 to 30 Nov 2028.",
        ),
        ("claim.submitted", CLAIM, "Claim CLM-2026-000042 received", "CLM-2026-000042"),
    ],
)
def test_ns_tc_01_customer_events(service, event_type, data, title, body_part):
    send(service, event_type, data)
    [n] = inbox(service)
    assert (n.recipient_id, n.title, n.category) == ("cust-1", title, event_type)
    assert body_part in n.body


def status(service, to_status, reason=None, claim_id="clm-1"):
    send(
        service,
        "claim.status_changed",
        {
            "claim_id": claim_id,
            "customer_id": "cust-1",
            "from_status": "IN_REVIEW",
            "to_status": to_status,
            "actor_id": "adj-1",
            "reason": reason,
        },
    )
    return inbox(service)[0]


def test_ns_tc_02_rejection_includes_reason_approval_does_not(service):
    send(service, "claim.submitted", CLAIM)
    approved = status(service, "APPROVED", reason="internal note")
    assert approved.body == "Claim CLM-2026-000042 has been approved."
    rejected = status(service, "REJECTED", reason="Damage pre-dates policy")
    assert rejected.body.endswith("Reason: Damage pre-dates policy")
    assert rejected.title == "Claim CLM-2026-000042 rejected"


def test_ns_tc_03_unknown_claim_number(service):
    n = status(service, "IN_REVIEW", claim_id="unknown")
    assert n.body == "Your claim is being reviewed by an adjuster."
    assert n.title == "Claim in review"


def fraud(service, requires_review, claim_id="clm-1", **extra):
    send(
        service,
        "fraud.assessed",
        {
            "claim_id": claim_id,
            "customer_id": "cust-1",
            "risk_score": 0.82,
            "risk_level": "HIGH",
            "requires_review": requires_review,
            **extra,
        },
    )


def test_ns_tc_04_fraud_alert_once_per_claim_for_staff_only(service):
    send(service, "claim.submitted", CLAIM)
    fraud(service, requires_review=False)
    assert inbox(service, ADJUSTER) == []
    fraud(service, requires_review=True)
    fraud(service, requires_review=True)
    [alert] = inbox(service, ADJUSTER)
    assert alert.recipient_id == "ADJUSTERS"
    assert alert.title == "Fraud review required: CLM-2026-000042"
    assert "score 0.82" in alert.body
    assert [n.category for n in inbox(service)] == ["claim.submitted"]  # customer never told


def test_ns_tc_04_alert_for_claim_seen_only_via_fraud_event(service):
    fraud(service, requires_review=True, claim_id="clm-x")
    assert inbox(service, ADJUSTER)[0].title == "Fraud review required: clm-x"


def test_ns_tc_05_idempotency_unknown_and_malformed(service):
    data = {"customer_id": "cust-1", "full_name": "Asha"}
    send(service, "customer.registered", data, event_id="evt-1")
    send(service, "customer.registered", data, event_id="evt-1")
    assert len(inbox(service)) == 1
    send(service, "document.uploaded", {"document_id": "d"})
    assert len(inbox(service)) == 1
    with pytest.raises(ValueError, match="malformed"):
        send(service, "policy.purchased", {"policy_id": "p"})


def test_ns_tc_09_extra_pii_in_events_never_rendered(service):
    send(
        service,
        "customer.registered",
        {
            "customer_id": "cust-1",
            "full_name": "Asha",
            "email": "asha@example.com",
            "phone": "+919876543210",
        },
    )
    [n] = inbox(service)
    assert "asha@example.com" not in n.body + n.title
    assert "9876543210" not in n.body + n.title


@pytest.mark.parametrize(
    ("amount", "text"),
    [
        ("0", "Rs 0.00"),
        ("999.5", "Rs 999.50"),
        ("21386.13", "Rs 21,386.13"),
        ("100000", "Rs 1,00,000.00"),
        ("12345678.9", "Rs 1,23,45,678.90"),
    ],
)
def test_rupees_use_indian_grouping(amount, text):
    from app.templates import rupees

    assert rupees(amount) == text
