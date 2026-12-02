import random
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.domain import PolicyStatus
from app.models import Policy
from app.schemas import QuoteRequest
from app.service import PolicyService
from insurance_common.auth import Principal, Role
from insurance_common.errors import (
    BusinessRuleViolation,
    ConflictError,
    ForbiddenError,
    NotFoundError,
)
from insurance_common.events import InMemoryPublisher
from tests.support import FakeClock, quote_payload

pytestmark = pytest.mark.unit

ALICE = Principal("alice", Role.CUSTOMER)
BOB = Principal("bob", Role.CUSTOMER)
ADMIN = Principal("admin", Role.ADMIN)
TODAY = date(2026, 12, 1)


class FakeRepository:
    def __init__(self) -> None:
        self.rows: dict[str, Policy] = {}

    def get(self, policy_id):
        return self.rows.get(policy_id)

    def number_exists(self, number):
        return any(p.policy_number == number for p in self.rows.values())

    def live_for_vehicle(self, reg, on_or_after, exclude_id=None):
        return next(
            (
                p
                for p in self.rows.values()
                if p.registration_number == reg
                and p.status == "ACTIVE"
                and p.latest_term.end_date >= on_or_after
                and p.id != exclude_id
            ),
            None,
        )

    def list(self, customer_id, status, today):
        raise NotImplementedError  # covered by integration tests against SQL

    def add(self, policy):
        self.rows[policy.id] = policy
        return policy

    def save(self, policy):
        return policy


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
def service(repo, publisher, clock):
    return PolicyService(repo, publisher, clock, rng=random.Random(7))


def buy(service, principal=ALICE, **overrides) -> Policy:
    return service.purchase(principal, QuoteRequest(**quote_payload(**overrides)))


def days_until(clock, target: date) -> None:
    clock.advance(days=(target - TODAY).days)


def test_ps_tc_10_purchase_creates_active_policy(service, publisher):
    policy = buy(service)
    assert policy.policy_number.startswith("MOT-2026-") and len(policy.policy_number) == 15
    assert service.status_of(policy) == PolicyStatus.ACTIVE
    [term] = policy.terms
    assert (term.start_date, term.end_date) == (TODAY, date(2027, 11, 30))
    assert term.total_premium == Decimal("21386.13")
    quote = service.quote(QuoteRequest(**quote_payload()))
    assert quote.premium.total_premium == term.total_premium


def test_ps_tc_11_vehicle_already_insured(service):
    buy(service)
    with pytest.raises(ConflictError) as exc:
        buy(service, principal=BOB, vehicle={"registration_number": "mh 12 ab 1234"})
    assert exc.value.code == "VEHICLE_ALREADY_INSURED"


def test_ps_tc_12_vehicle_insurable_after_cancellation(service):
    policy = buy(service)
    service.cancel(ALICE, policy.id, "Vehicle sold")
    assert buy(service, principal=BOB).customer_id == "bob"


def test_policy_number_retries_on_collision(service, repo):
    first = buy(service)
    service.rng = random.Random(7)  # replay the same sequence: first draw collides
    second = buy(service, vehicle={"registration_number": "KA01AB0001"})
    assert second.policy_number != first.policy_number


def test_ps_tc_15_policy_expires_after_end_date(service, clock):
    policy = buy(service)
    days_until(clock, date(2027, 11, 30))
    assert service.status_of(policy) == PolicyStatus.ACTIVE
    clock.advance(days=1)
    assert service.status_of(policy) == PolicyStatus.EXPIRED


def test_ps_tc_18_cancel_active_policy(service, publisher):
    policy = buy(service)
    service.cancel(ALICE, policy.id, "Vehicle sold")
    assert service.status_of(policy) == PolicyStatus.CANCELLED
    assert policy.cancellation_reason == "Vehicle sold"
    [event] = publisher.of_type("policy.cancelled")
    assert event.data == {"policy_id": policy.id, "customer_id": "alice", "reason": "Vehicle sold"}


def test_ps_tc_19_cannot_cancel_cancelled_or_expired(service, clock):
    cancelled = buy(service)
    service.cancel(ALICE, cancelled.id, "first")
    with pytest.raises(BusinessRuleViolation) as exc:
        service.cancel(ALICE, cancelled.id, "again")
    assert exc.value.code == "POLICY_NOT_CANCELLABLE"

    expired = buy(service, vehicle={"registration_number": "KA01AB0001"})
    days_until(clock, date(2027, 12, 1))
    with pytest.raises(BusinessRuleViolation):
        service.cancel(ALICE, expired.id, "late")


def test_ps_tc_26_admin_can_cancel_adjuster_cannot(service):
    policy = buy(service)
    with pytest.raises(ForbiddenError):
        service.cancel(Principal("adj", Role.ADJUSTER), policy.id, "no")
    service.cancel(ADMIN, policy.id, "Fraud confirmed")
    assert policy.status == "CANCELLED"


def test_ps_tc_16_other_customer_gets_not_found(service):
    policy = buy(service)
    for action in (
        lambda: service.get(BOB, policy.id),
        lambda: service.cancel(BOB, policy.id, "mine now"),
        lambda: service.renew(BOB, policy.id),
    ):
        with pytest.raises(NotFoundError):
            action()


def test_ps_tc_20_cancelled_policy_not_renewable(service, clock):
    policy = buy(service)
    service.cancel(ALICE, policy.id, "Vehicle sold")
    days_until(clock, date(2027, 11, 15))
    with pytest.raises(BusinessRuleViolation) as exc:
        service.renew(ALICE, policy.id)
    assert exc.value.code == "POLICY_CANCELLED_NOT_RENEWABLE"


def test_ps_tc_21_renew_active_at_window_open_is_continuous(service, clock, publisher):
    policy = buy(service)
    days_until(clock, date(2027, 10, 31))  # exactly 30 days before 30 Nov 2027
    service.renew(ALICE, policy.id)
    first, second = policy.terms
    assert second.term_number == 2
    assert second.start_date == first.end_date + timedelta(days=1) == date(2027, 12, 1)
    assert second.end_date == date(2028, 11, 30)
    [event] = publisher.of_type("policy.renewed")
    assert event.data["term_number"] == 2
    assert event.data["new_start_date"] == "2027-12-01"


def test_ps_tc_22_renew_active_too_early(service, clock):
    policy = buy(service)
    days_until(clock, date(2027, 10, 30))  # 31 days before end
    with pytest.raises(BusinessRuleViolation) as exc:
        service.renew(ALICE, policy.id)
    assert exc.value.code == "RENEWAL_WINDOW_CLOSED"


def test_ps_tc_23_renew_expired_within_grace(service, clock):
    policy = buy(service)
    days_until(clock, date(2028, 2, 28))  # 90 days after 30 Nov 2027
    service.renew(ALICE, policy.id)
    assert policy.latest_term.start_date == date(2028, 2, 28)
    assert service.status_of(policy) == PolicyStatus.ACTIVE


def test_ps_tc_23_renew_expired_after_grace(service, clock):
    policy = buy(service)
    days_until(clock, date(2028, 2, 29))  # 91 days after
    with pytest.raises(BusinessRuleViolation) as exc:
        service.renew(ALICE, policy.id)
    assert exc.value.code == "RENEWAL_WINDOW_CLOSED"


def test_ps_tc_24_renew_expired_when_vehicle_insured_elsewhere(service, clock):
    policy = buy(service)
    days_until(clock, date(2027, 12, 10))
    buy(service, principal=BOB)  # vehicle sold to Bob, who insures it
    with pytest.raises(ConflictError):
        service.renew(ALICE, policy.id)


def test_ps_tc_25_renewal_reprices_for_vehicle_age(service, clock):
    policy = buy(service)  # 2024 car, age 2 -> 20 % depreciation
    days_until(clock, date(2027, 11, 15))
    service.renew(ALICE, policy.id)  # new term starts 2027 -> age 3 -> 30 %
    assert policy.terms[0].idv == Decimal("560000.00")
    assert policy.terms[1].idv == Decimal("490000.00")


def test_renewal_blocked_when_vehicle_ages_out(service, clock):
    policy = buy(service, vehicle={"manufacture_year": 2011})  # age 15 now
    days_until(clock, date(2027, 11, 15))  # next term would be age 16
    with pytest.raises(BusinessRuleViolation) as exc:
        service.renew(ALICE, policy.id)
    assert exc.value.code == "VEHICLE_AGE_NOT_INSURABLE"


def test_ps_tc_27_purchase_event_has_no_pii_and_money_as_string(service, publisher):
    policy = buy(service)
    [event] = publisher.of_type("policy.purchased")
    assert event.data == {
        "policy_id": policy.id,
        "customer_id": "alice",
        "policy_number": policy.policy_number,
        "start_date": "2026-12-01",
        "end_date": "2027-11-30",
        "premium": "21386.13",
    }
