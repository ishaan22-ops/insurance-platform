"""Use cases and business rules (specs/business-rules.md). No FastAPI or SQL here."""

import logging
import random
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from app import domain
from app.domain import CoverageType, PolicyStatus, Premium, VehicleType
from app.models import Policy, PolicyTerm
from app.repository import PolicyRepository
from app.schemas import QuoteRequest
from insurance_common.api_types import money_str
from insurance_common.auth import Principal, Role
from insurance_common.errors import ForbiddenError
from insurance_common.events import Event, EventPublisher, publish_safely

logger = logging.getLogger(__name__)

SERVICE_NAME = "policy-service"


@dataclass(frozen=True)
class Quote:
    coverage_type: CoverageType
    start_date: date
    end_date: date
    vehicle_age: int
    premium: Premium


class PolicyService:
    def __init__(
        self,
        repo: PolicyRepository,
        publisher: EventPublisher,
        clock: Callable[[], datetime],
        rng: random.Random | None = None,
    ) -> None:
        self.repo = repo
        self.publisher = publisher
        self.clock = clock
        self.rng = rng or random.SystemRandom()

    def today(self) -> date:
        return domain.business_date(self.clock())

    def status_of(self, policy: Policy) -> PolicyStatus:
        return domain.effective_status(policy.status, policy.latest_term.end_date, self.today())

    # --- quote & purchase --------------------------------------------------------------

    def quote(self, request: QuoteRequest) -> Quote:
        today = self.today()
        start = request.start_date or today
        domain.check_start_date(start, today)  # BR-POL-05
        vehicle = request.vehicle
        age = domain.vehicle_age(vehicle.manufacture_year, start)  # BR-POL-14
        premium = domain.calculate_premium(
            vehicle.vehicle_type,
            vehicle.engine_cc,
            vehicle.ex_showroom_price,
            request.coverage_type,
            request.claim_free_years,
            age,
        )
        return Quote(request.coverage_type, start, domain.term_end(start), age, premium)

    def purchase(self, principal: Principal, request: QuoteRequest) -> Policy:
        quote = self.quote(request)
        vehicle = request.vehicle
        # BR-POL-02
        if self.repo.live_for_vehicle(vehicle.registration_number, quote.start_date):
            raise domain.VehicleAlreadyInsured()

        now = self.clock()
        policy = Policy(
            id=str(uuid.uuid4()),
            policy_number=self._new_policy_number(),
            customer_id=principal.subject,
            status=PolicyStatus.ACTIVE.value,
            coverage_type=request.coverage_type.value,
            registration_number=vehicle.registration_number,
            vehicle_type=vehicle.vehicle_type.value,
            make=vehicle.make,
            model=vehicle.model,
            manufacture_year=vehicle.manufacture_year,
            engine_cc=vehicle.engine_cc,
            ex_showroom_price=vehicle.ex_showroom_price,
            claim_free_years=request.claim_free_years,
            created_at=now,
            updated_at=now,
        )
        policy.terms.append(_term(1, quote.start_date, quote.premium, now))
        self.repo.add(policy)
        logger.info(
            "policy purchased",
            extra={
                "event": "policy.purchased",
                "policy_id": policy.id,
                "customer_id": policy.customer_id,
            },
        )
        self._publish(
            "policy.purchased",
            {
                "policy_id": policy.id,
                "customer_id": policy.customer_id,
                "policy_number": policy.policy_number,
                "start_date": quote.start_date.isoformat(),
                "end_date": quote.end_date.isoformat(),
                "premium": money_str(quote.premium.total_premium),
            },
        )
        return policy

    def _new_policy_number(self) -> str:
        """BR-POL-10."""
        year = self.today().year
        while True:
            number = f"MOT-{year}-{self.rng.randint(0, 999_999):06d}"
            if not self.repo.number_exists(number):
                return number

    # --- read ----------------------------------------------------------------------------

    def get(self, principal: Principal, policy_id: str) -> Policy:
        policy = self.repo.get(policy_id)
        # BR-POL-12: 404 for other customers' policies so ids can't be probed.
        if policy is None or (not principal.is_staff() and policy.customer_id != principal.subject):
            raise domain.PolicyNotFound()
        return policy

    def list(
        self, principal: Principal, status: PolicyStatus | None, customer_id: str | None
    ) -> list[Policy]:
        owner = customer_id if principal.is_staff() else principal.subject
        return self.repo.list(owner, status, self.today())

    # --- cancel & renew ------------------------------------------------------------------

    def cancel(self, principal: Principal, policy_id: str, reason: str) -> Policy:
        policy = self.get(principal, policy_id)
        is_owner = policy.customer_id == principal.subject
        if not (is_owner or principal.role == Role.ADMIN):  # BR-POL-09
            raise ForbiddenError("Only the policyholder or an admin can cancel a policy")
        if self.status_of(policy) != PolicyStatus.ACTIVE:
            raise domain.rule("POLICY_NOT_CANCELLABLE", "Only an active policy can be cancelled")

        now = self.clock()
        policy.status = PolicyStatus.CANCELLED.value
        policy.cancelled_at = now
        policy.cancellation_reason = reason
        policy.updated_at = now
        self.repo.save(policy)
        logger.info("policy cancelled", extra={"event": "policy.cancelled", "policy_id": policy.id})
        self._publish(
            "policy.cancelled",
            {"policy_id": policy.id, "customer_id": policy.customer_id, "reason": reason},
        )
        return policy

    def renew(self, principal: Principal, policy_id: str) -> Policy:
        policy = self.get(principal, policy_id)
        if policy.customer_id != principal.subject:
            raise domain.PolicyNotFound()

        status = self.status_of(policy)
        if status == PolicyStatus.CANCELLED:  # BR-POL-01
            raise domain.rule(
                "POLICY_CANCELLED_NOT_RENEWABLE", "A cancelled policy cannot be renewed"
            )

        today = self.today()
        latest = policy.latest_term
        if status == PolicyStatus.ACTIVE:  # BR-POL-06
            if today < latest.end_date - timedelta(days=domain.RENEW_BEFORE_END_DAYS):
                raise domain.rule(
                    "RENEWAL_WINDOW_CLOSED",
                    f"Renewal opens {domain.RENEW_BEFORE_END_DAYS} days before the policy ends",
                )
            new_start = latest.end_date + timedelta(days=1)
        else:  # EXPIRED, BR-POL-07
            if today > latest.end_date + timedelta(days=domain.RENEWAL_GRACE_DAYS):
                raise domain.rule(
                    "RENEWAL_WINDOW_CLOSED",
                    f"Expired policies can be renewed within {domain.RENEWAL_GRACE_DAYS} days",
                )
            new_start = today
            if self.repo.live_for_vehicle(policy.registration_number, new_start, policy.id):
                raise domain.VehicleAlreadyInsured()  # BR-POL-02

        premium = domain.calculate_premium(  # BR-POL-08
            VehicleType(policy.vehicle_type),
            policy.engine_cc,
            policy.ex_showroom_price,
            CoverageType(policy.coverage_type),
            policy.claim_free_years,
            domain.vehicle_age(policy.manufacture_year, new_start),
        )
        now = self.clock()
        term = _term(latest.term_number + 1, new_start, premium, now)
        policy.terms.append(term)
        policy.updated_at = now
        self.repo.save(policy)
        logger.info(
            "policy renewed",
            extra={"event": "policy.renewed", "policy_id": policy.id, "term": term.term_number},
        )
        self._publish(
            "policy.renewed",
            {
                "policy_id": policy.id,
                "customer_id": policy.customer_id,
                "term_number": term.term_number,
                "new_start_date": term.start_date.isoformat(),
                "new_end_date": term.end_date.isoformat(),
            },
        )
        return policy

    def _publish(self, event_type: str, data: dict) -> None:
        publish_safely(
            self.publisher, Event(event_type=event_type, producer=SERVICE_NAME, data=data)
        )


def _term(number: int, start: date, premium: Premium, now: datetime) -> PolicyTerm:
    return PolicyTerm(
        id=str(uuid.uuid4()),
        term_number=number,
        start_date=start,
        end_date=domain.term_end(start),
        idv=premium.idv,
        own_damage_premium=premium.own_damage_premium,
        ncb_percent=premium.ncb_percent,
        ncb_discount=premium.ncb_discount,
        third_party_premium=premium.third_party_premium,
        net_premium=premium.net_premium,
        gst=premium.gst,
        total_premium=premium.total_premium,
        created_at=now,
    )
