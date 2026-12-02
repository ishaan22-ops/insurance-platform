import random
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.domain import ClaimStatus, PolicyTermSnapshot, ReviewOutcome
from app.models import Claim
from app.policy_client import PolicyServiceUnavailable
from app.schemas import ClaimSubmission
from app.service import ClaimService, FraudThresholds
from insurance_common.auth import Principal, Role
from insurance_common.errors import BusinessRuleViolation, ConflictError, NotFoundError
from insurance_common.events import Event, InMemoryPublisher
from tests.support import (
    TODAY,
    FakeClock,
    FakePolicyClient,
    document_event_data,
    fraud_event_data,
    make_policy,
    submission,
)

pytestmark = pytest.mark.unit

ALICE = Principal("cust-1", Role.CUSTOMER)
ADJ = Principal("adj-1", Role.ADJUSTER)
S = ClaimStatus


class FakeRepository:
    def __init__(self) -> None:
        self.rows: dict[str, Claim] = {}
        self.processed: set[str] = set()
        self.commits = 0

    def get(self, claim_id):
        return self.rows.get(claim_id)

    def number_exists(self, number):
        return any(c.claim_number == number for c in self.rows.values())

    def find_open_duplicate(self, policy_id, incident_date, claim_type):
        open_ = {"SUBMITTED", "IN_REVIEW", "APPROVED"}
        return next(
            (
                c
                for c in self.rows.values()
                if (c.policy_id, c.incident_date, c.claim_type)
                == (policy_id, incident_date, claim_type)
                and c.status in open_
            ),
            None,
        )

    def list(self, customer_id, status):
        raise NotImplementedError  # SQL behaviour covered by integration tests

    def get_document(self, document_id):
        for claim in self.rows.values():
            for doc in claim.documents:
                if doc.document_id == document_id:
                    return doc
        return None

    def is_processed(self, event_id):
        return event_id in self.processed

    def mark_processed(self, event_id, event_type, at):
        self.processed.add(event_id)

    def add(self, claim):
        self.rows[claim.id] = claim
        return claim

    def commit(self):
        self.commits += 1


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def publisher():
    return InMemoryPublisher()


@pytest.fixture
def repo():
    return FakeRepository()


@pytest.fixture
def policies():
    return FakePolicyClient(make_policy())


@pytest.fixture
def service(repo, publisher, clock, policies):
    return ClaimService(repo, publisher, clock, FraudThresholds(), policies, rng=random.Random(3))


def submit(service, principal=ALICE, **overrides) -> Claim:
    return service.submit(principal, ClaimSubmission(**submission(**overrides)), "token-abc")


def event(event_type: str, data: dict, event_id: str | None = None) -> Event:
    kwargs = {"event_id": event_id} if event_id else {}
    return Event(event_type=event_type, producer="test", data=data, **kwargs)


def assess(service, claim, **kwargs):
    service.handle_event(event("fraud.assessed", fraud_event_data(claim.id, **kwargs)))


def to_review(service, claim):
    service.transition(ADJ, claim.id, S.IN_REVIEW, None, None)


def rule_code(fn) -> str:
    with pytest.raises(BusinessRuleViolation) as exc:
        fn()
    return exc.value.code


# --- submission ------------------------------------------------------------------------


def test_cl_tc_01_valid_submission(service, publisher, policies):
    claim = submit(service)
    assert claim.status == "SUBMITTED"
    assert claim.claim_number.startswith("CLM-2026-") and len(claim.claim_number) == 15
    assert claim.fraud_review_status == "NOT_REQUIRED"
    assert [(h.from_status, h.to_status, h.actor_role) for h in claim.history] == [
        (None, "SUBMITTED", "CUSTOMER")
    ]
    assert policies.calls == [("pol-1", "token-abc")]
    [evt] = publisher.of_type("claim.submitted")
    assert evt.data == {
        "claim_id": claim.id,
        "claim_number": claim.claim_number,
        "customer_id": "cust-1",
        "policy_id": "pol-1",
        "vehicle_registration_number": "MH12AB1234",
        "claim_type": "OWN_DAMAGE",
        "claimed_amount": "45000.00",
        "incident_date": "2026-11-28",
        "incident_time": None,
        "witness_count": None,
        "fir_provided": False,
        "description": claim.description,
        "policy_term_start_date": "2026-06-01",
        "idv": "560000.00",
    }


def test_fraud_signals_captured(service, publisher):
    submit(service, incident_time="23:15", witness_count=0)
    [evt] = publisher.of_type("claim.submitted")
    assert (evt.data["incident_time"], evt.data["witness_count"]) == ("23:15", 0)


@pytest.mark.parametrize("status", ["EXPIRED", "CANCELLED"])
def test_cl_tc_02_policy_not_active(repo, publisher, clock, status):
    service = ClaimService(
        repo, publisher, clock, FraudThresholds(), FakePolicyClient(make_policy(status=status))
    )
    assert rule_code(lambda: submit(service)) == "POLICY_NOT_ACTIVE"


def test_cl_tc_03_unknown_or_foreign_policy(repo, publisher, clock):
    service = ClaimService(
        repo,
        publisher,
        clock,
        FraudThresholds(),
        FakePolicyClient(make_policy(customer_id="someone-else")),
    )
    assert rule_code(lambda: submit(service)) == "POLICY_NOT_FOUND"
    assert rule_code(lambda: submit(service, policy_id="nope")) == "POLICY_NOT_FOUND"


def test_cl_tc_04_fir_threshold_boundary(service):
    submit(service, claimed_amount="50000.00")
    code = rule_code(lambda: submit(service, claimed_amount="50000.01", incident_date="2026-11-27"))
    assert code == "FIR_REQUIRED"
    claim = submit(
        service, claimed_amount="50000.01", incident_date="2026-11-27", fir_number="MH/PUN/1"
    )
    assert claim.fir_number == "MH/PUN/1"


def test_cl_tc_05_theft_always_needs_fir(service):
    assert (
        rule_code(lambda: submit(service, claim_type="THEFT", claimed_amount="10000"))
        == "FIR_REQUIRED"
    )


def test_cl_tc_06_reporting_window(service):
    submit(service, incident_date=(TODAY - timedelta(days=30)).isoformat())
    late = (TODAY - timedelta(days=31)).isoformat()
    assert rule_code(lambda: submit(service, incident_date=late)) == "LATE_REPORTING"


def test_cl_tc_07_incident_dates(repo, publisher, clock):
    assert (
        rule_code(
            lambda: submit(
                ClaimService(
                    repo, publisher, clock, FraudThresholds(), FakePolicyClient(make_policy())
                ),
                incident_date="2026-12-02",
            )
        )
        == "INCIDENT_IN_FUTURE"
    )
    # Policy started 25 Nov; incident on 24 Nov is before cover.
    late_start = FakePolicyClient(make_policy(start=date(2026, 11, 25)))
    service = ClaimService(repo, publisher, clock, FraudThresholds(), late_start)
    assert (
        rule_code(lambda: submit(service, incident_date="2026-11-24")) == "INCIDENT_OUTSIDE_COVER"
    )


def test_cl_tc_07_incident_in_renewal_gap_not_covered(repo, publisher, clock):
    # Term 1 ended 2026-11-10; renewed (after expiry) from 2026-11-20. 15 Nov is in the gap.
    gap = make_policy(
        start=date(2025, 11, 11),
        extra_terms=[PolicyTermSnapshot(date(2026, 11, 20), date(2027, 11, 19), Decimal("500000"))],
    )
    service = ClaimService(repo, publisher, clock, FraudThresholds(), FakePolicyClient(gap))
    assert (
        rule_code(lambda: submit(service, incident_date="2026-11-15")) == "INCIDENT_OUTSIDE_COVER"
    )
    assert submit(service, incident_date="2026-11-21").status == "SUBMITTED"


def test_cl_tc_08_amount_caps(service):
    submit(service, claimed_amount="560000.00", fir_number="F/1")
    code = rule_code(
        lambda: submit(
            service, claimed_amount="560000.01", fir_number="F/1", incident_date="2026-11-27"
        )
    )
    assert code == "AMOUNT_EXCEEDS_COVER"
    submit(service, claim_type="THIRD_PARTY", claimed_amount="750000", fir_number="F/2")
    code = rule_code(
        lambda: submit(
            service,
            claim_type="THIRD_PARTY",
            claimed_amount="750000.01",
            fir_number="F/2",
            incident_date="2026-11-27",
        )
    )
    assert code == "AMOUNT_EXCEEDS_COVER"


def test_cl_tc_08_cap_uses_term_covering_incident(repo, publisher, clock):
    renewed = make_policy(
        start=date(2025, 11, 1),
        idv="600000",
        extra_terms=[PolicyTermSnapshot(date(2026, 11, 1), date(2027, 10, 31), Decimal("100000"))],
    )
    service = ClaimService(repo, publisher, clock, FraudThresholds(), FakePolicyClient(renewed))
    # 28 Nov falls in term 2, whose IDV is 1,00,000
    code = rule_code(lambda: submit(service, claimed_amount="150000", fir_number="F/1"))
    assert code == "AMOUNT_EXCEEDS_COVER"


def test_cl_tc_09_third_party_only_policy(repo, publisher, clock):
    service = ClaimService(
        repo,
        publisher,
        clock,
        FraudThresholds(),
        FakePolicyClient(make_policy(coverage="THIRD_PARTY_ONLY")),
    )
    assert rule_code(lambda: submit(service)) == "COVERAGE_NOT_APPLICABLE"
    assert submit(service, claim_type="THIRD_PARTY").claim_type == "THIRD_PARTY"


def test_cl_tc_10_duplicate_open_claim(service):
    first = submit(service)
    with pytest.raises(ConflictError) as exc:
        submit(service)
    assert exc.value.code == "DUPLICATE_CLAIM"
    service.transition(ADJ, first.id, S.REJECTED, "Not covered", None)
    assert submit(service).status == "SUBMITTED"


def test_cl_tc_11_policy_service_down_stores_nothing(service, policies, repo, publisher):
    policies.unavailable = True
    with pytest.raises(PolicyServiceUnavailable) as exc:
        submit(service)
    assert exc.value.status_code == 503
    assert repo.rows == {}
    assert publisher.events == []


@pytest.mark.parametrize(
    ("amount", "expected"), [("100000", "NOT_REQUIRED"), ("100000.01", "PENDING")]
)
def test_cl_tc_13_fraud_review_amount_threshold(service, amount, expected):
    assert submit(service, claimed_amount=amount, fir_number="F/1").fraud_review_status == expected


def test_cl_tc_13_threshold_is_configurable(repo, publisher, clock, policies):
    service = ClaimService(
        repo, publisher, clock, FraudThresholds(amount=Decimal("20000")), policies
    )
    assert submit(service).fraud_review_status == "PENDING"


# --- lifecycle ---------------------------------------------------------------------------

ALLOWED = [
    (S.SUBMITTED, S.IN_REVIEW),
    (S.SUBMITTED, S.REJECTED),
    (S.IN_REVIEW, S.APPROVED),
    (S.IN_REVIEW, S.REJECTED),
    (S.APPROVED, S.CLOSED),
    (S.REJECTED, S.CLOSED),
]


@pytest.mark.parametrize(("start", "target"), [(a, b) for a in S for b in S])
def test_cl_tc_16_transition_matrix(service, start, target):
    claim = submit(service)
    assess(service, claim)
    claim.status = start.value
    if (start, target) in ALLOWED:
        service.transition(ADJ, claim.id, target, "Because reasons", None)
        assert claim.status == target
    else:
        code = rule_code(lambda: service.transition(ADJ, claim.id, target, "Because reasons", None))
        assert code == "INVALID_STATUS_TRANSITION"


def test_cl_tc_15_history_records_every_step(service, publisher):
    claim = submit(service)
    assess(service, claim)
    to_review(service, claim)
    service.transition(ADJ, claim.id, S.APPROVED, None, None)
    service.transition(ADJ, claim.id, S.CLOSED, "Settled", None)
    assert [(h.from_status, h.to_status, h.actor_id) for h in claim.history] == [
        (None, "SUBMITTED", "cust-1"),
        ("SUBMITTED", "IN_REVIEW", "adj-1"),
        ("IN_REVIEW", "APPROVED", "adj-1"),
        ("APPROVED", "CLOSED", "adj-1"),
    ]
    events = publisher.of_type("claim.status_changed")
    assert [e.data["to_status"] for e in events] == ["IN_REVIEW", "APPROVED", "CLOSED"]
    assert events[0].data == {
        "claim_id": claim.id,
        "customer_id": "cust-1",
        "from_status": "SUBMITTED",
        "to_status": "IN_REVIEW",
        "actor_id": "adj-1",
        "reason": None,
    }


@pytest.mark.parametrize("reason", [None, "", "no"])
def test_cl_tc_17_reject_requires_reason(service, reason):
    claim = submit(service)
    assert (
        rule_code(lambda: service.transition(ADJ, claim.id, S.REJECTED, reason, None))
        == "REASON_REQUIRED"
    )


def test_rejection_reason_recorded(service):
    claim = submit(service)
    service.transition(ADJ, claim.id, S.REJECTED, "Pre-existing damage", None)
    assert claim.decision_reason == "Pre-existing damage"
    assert claim.history[-1].reason == "Pre-existing damage"


def test_cl_tc_18_approval_needs_fraud_assessment(service):
    claim = submit(service)
    to_review(service, claim)
    assert (
        rule_code(lambda: service.transition(ADJ, claim.id, S.APPROVED, None, None))
        == "FRAUD_ASSESSMENT_PENDING"
    )


def test_cl_tc_19_approval_blocked_until_review_cleared(service):
    claim = submit(service)
    assess(service, claim, score=0.85)
    assert claim.fraud_review_status == "PENDING"
    to_review(service, claim)
    assert (
        rule_code(lambda: service.transition(ADJ, claim.id, S.APPROVED, None, None))
        == "FRAUD_REVIEW_REQUIRED"
    )
    service.fraud_review(ADJ, claim.id, ReviewOutcome.CLEARED, "Verified with garage")
    assert claim.fraud_review_status == "CLEARED"
    assert claim.fraud_reviewed_by == "adj-1"
    service.transition(ADJ, claim.id, S.APPROVED, None, None)
    assert claim.status == "APPROVED"


def test_cl_tc_20_fir_document_gate(service):
    claim = submit(service, claimed_amount="80000", fir_number="MH/1")
    assess(service, claim)
    to_review(service, claim)
    approve = lambda: service.transition(ADJ, claim.id, S.APPROVED, None, None)
    assert rule_code(approve) == "FIR_DOCUMENT_REQUIRED"
    service.handle_event(
        event("document.validated", document_event_data(claim.id, "d1", "VEHICLE_PHOTO"))
    )
    assert rule_code(approve) == "FIR_DOCUMENT_REQUIRED"
    service.handle_event(
        event("document.validated", document_event_data(claim.id, "d2", "FIR", is_valid=False))
    )
    assert rule_code(approve) == "FIR_DOCUMENT_REQUIRED"
    service.handle_event(event("document.validated", document_event_data(claim.id, "d3", "FIR")))
    approve()
    assert claim.status == "APPROVED"


@pytest.mark.parametrize(
    ("amount", "expected"), [(None, "45000.00"), ("30000.50", "30000.50"), ("45000", "45000.00")]
)
def test_cl_tc_21_approved_amount(service, amount, expected):
    claim = submit(service)
    assess(service, claim)
    to_review(service, claim)
    service.transition(ADJ, claim.id, S.APPROVED, None, Decimal(amount) if amount else None)
    assert claim.approved_amount == Decimal(expected)


@pytest.mark.parametrize("amount", ["0", "-1", "45000.01"])
def test_cl_tc_21_invalid_approved_amount(service, amount):
    claim = submit(service)
    assess(service, claim)
    to_review(service, claim)
    code = rule_code(lambda: service.transition(ADJ, claim.id, S.APPROVED, None, Decimal(amount)))
    assert code == "INVALID_APPROVED_AMOUNT"
    assert claim.status == "IN_REVIEW"


def test_cl_tc_22_confirmed_fraud_rejects(service, publisher):
    claim = submit(service, claimed_amount="150000", fir_number="F/1")
    service.fraud_review(ADJ, claim.id, ReviewOutcome.CONFIRMED_FRAUD, "Staged accident")
    assert claim.status == "REJECTED"
    assert claim.fraud_review_status == "CONFIRMED_FRAUD"
    assert claim.decision_reason == "Staged accident"
    assert publisher.of_type("claim.status_changed")[-1].data["to_status"] == "REJECTED"


def test_cl_tc_22_review_only_when_pending(service):
    claim = submit(service)
    review = lambda: service.fraud_review(ADJ, claim.id, ReviewOutcome.CLEARED, "ok")
    assert rule_code(review) == "FRAUD_REVIEW_NOT_PENDING"
    assess(service, claim, score=0.9)
    service.fraud_review(ADJ, claim.id, ReviewOutcome.CLEARED, "ok")
    assert rule_code(review) == "FRAUD_REVIEW_NOT_PENDING"


def test_customer_cannot_see_others_claim(service):
    claim = submit(service)
    with pytest.raises(NotFoundError):
        service.get(Principal("cust-2", Role.CUSTOMER), claim.id)
    assert service.get(ADJ, claim.id) is claim


# --- events ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("score", "requires_review", "expected"),
    [(0.69, False, "NOT_REQUIRED"), (0.70, False, "PENDING"), (0.1, True, "PENDING")],
)
def test_cl_tc_24_assessment_escalates(service, score, requires_review, expected):
    claim = submit(service)
    assess(service, claim, score=score, requires_review=requires_review)
    assert claim.fraud_review_status == expected
    assert claim.fraud_risk_score == score
    assert (claim.category, claim.severity, claim.fraud_source) == (
        "COLLISION",
        "LOW",
        "rules_fallback",
    )
    assert claim.fraud_assessed_at is not None


def test_cl_tc_25_assessment_never_downgrades(service):
    pending = submit(service, claimed_amount="150000", fir_number="F/1")
    assess(service, pending, score=0.05)
    assert pending.fraud_review_status == "PENDING"

    cleared = submit(service, incident_date="2026-11-27")
    assess(service, cleared, score=0.9)
    service.fraud_review(ADJ, cleared.id, ReviewOutcome.CLEARED, "ok")
    assess(service, cleared, score=0.95)
    assert cleared.fraud_review_status == "CLEARED"


def test_cl_tc_25_assessment_ignored_for_decided_claims(service):
    claim = submit(service)
    service.transition(ADJ, claim.id, S.REJECTED, "Not covered", None)
    assess(service, claim, score=0.99)
    assert claim.fraud_review_status == "NOT_REQUIRED"
    assert claim.fraud_risk_score == 0.99  # stored for the record


def test_cl_tc_26_duplicate_event_applied_once(service, repo):
    claim = submit(service)
    evt = event("document.validated", document_event_data(claim.id), event_id="evt-1")
    service.handle_event(evt)
    claim.documents[0].is_valid = False  # would be overwritten if re-applied
    service.handle_event(evt)
    assert claim.documents[0].is_valid is False
    assert repo.processed == {"evt-1"}


def test_cl_tc_27_unknown_claim_acknowledged(service, repo, caplog):
    service.handle_event(event("fraud.assessed", fraud_event_data("ghost"), event_id="evt-x"))
    service.handle_event(
        event("document.validated", document_event_data("ghost"), event_id="evt-y")
    )
    assert repo.processed == {"evt-x", "evt-y"}
    assert sum(r.message == "event for unknown claim" for r in caplog.records) == 2


def test_cl_tc_28_document_upsert_latest_wins(service):
    claim = submit(service)
    service.handle_event(
        event("document.validated", document_event_data(claim.id, "d1", "FIR", is_valid=False))
    )
    service.handle_event(
        event("document.validated", document_event_data(claim.id, "d1", "FIR", is_valid=True))
    )
    assert len(claim.documents) == 1
    assert claim.documents[0].is_valid is True


def test_cl_tc_29_unhandled_event_type_ignored(service, repo):
    service.handle_event(event("policy.purchased", {"policy_id": "p"}, event_id="evt-p"))
    assert repo.processed == set()


def test_malformed_payload_raises_for_retry(service):
    with pytest.raises(ValueError, match="malformed"):
        service.handle_event(event("fraud.assessed", {"claim_id": "c", "risk_score": 7}))


def test_submit_without_policy_client_fails_loudly(repo, publisher, clock):
    service = ClaimService(repo, publisher, clock, FraudThresholds())
    with pytest.raises(RuntimeError, match="policy client"):
        submit(service)
