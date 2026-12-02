"""Pure claim rules (specs/business-rules.md). No I/O."""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum

from insurance_common.errors import BusinessRuleViolation, ConflictError, NotFoundError

FIR_REQUIRED_ABOVE = Decimal("50000")  # BR-CLM-02: strictly above
THIRD_PARTY_CAP = Decimal("750000")  # BR-CLM-03
REPORTING_WINDOW_DAYS = 30  # BR-CLM-04


class ClaimType(StrEnum):
    OWN_DAMAGE = "OWN_DAMAGE"
    THEFT = "THEFT"
    FIRE = "FIRE"
    NATURAL_CALAMITY = "NATURAL_CALAMITY"
    THIRD_PARTY = "THIRD_PARTY"
    GLASS = "GLASS"


class ClaimStatus(StrEnum):
    SUBMITTED = "SUBMITTED"
    IN_REVIEW = "IN_REVIEW"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CLOSED = "CLOSED"


class FraudReviewStatus(StrEnum):
    NOT_REQUIRED = "NOT_REQUIRED"
    PENDING = "PENDING"
    CLEARED = "CLEARED"
    CONFIRMED_FRAUD = "CONFIRMED_FRAUD"


class ReviewOutcome(StrEnum):
    CLEARED = "CLEARED"
    CONFIRMED_FRAUD = "CONFIRMED_FRAUD"


# BR-CLM-11
TRANSITIONS: dict[ClaimStatus, set[ClaimStatus]] = {
    ClaimStatus.SUBMITTED: {ClaimStatus.IN_REVIEW, ClaimStatus.REJECTED},
    ClaimStatus.IN_REVIEW: {ClaimStatus.APPROVED, ClaimStatus.REJECTED},
    ClaimStatus.APPROVED: {ClaimStatus.CLOSED},
    ClaimStatus.REJECTED: {ClaimStatus.CLOSED},
    ClaimStatus.CLOSED: set(),
}
OPEN_STATUSES = {ClaimStatus.SUBMITTED, ClaimStatus.IN_REVIEW, ClaimStatus.APPROVED}
UNDECIDED_STATUSES = {ClaimStatus.SUBMITTED, ClaimStatus.IN_REVIEW}


class ClaimNotFound(NotFoundError):
    def __init__(self) -> None:
        super().__init__("Claim not found", "CLAIM_NOT_FOUND")


class DuplicateClaim(ConflictError):
    def __init__(self) -> None:
        super().__init__(
            "An open claim already exists for this policy, incident date and type",
            "DUPLICATE_CLAIM",
        )


def rule(code: str, message: str) -> BusinessRuleViolation:
    return BusinessRuleViolation(message, code)


@dataclass(frozen=True)
class PolicyTermSnapshot:
    start_date: date
    end_date: date
    idv: Decimal


@dataclass(frozen=True)
class PolicySnapshot:
    """What claim-service needs from policy-service's Policy response."""

    id: str
    policy_number: str
    customer_id: str
    registration_number: str
    status: str
    coverage_type: str
    terms: list[PolicyTermSnapshot]

    def term_covering(self, day: date) -> PolicyTermSnapshot | None:
        return next((t for t in self.terms if t.start_date <= day <= t.end_date), None)


def fir_required(claim_type: ClaimType, amount: Decimal) -> bool:
    """BR-CLM-02, BR-CLM-06."""
    return claim_type == ClaimType.THEFT or amount > FIR_REQUIRED_ABOVE


def check_submission(
    policy: PolicySnapshot,
    claim_type: ClaimType,
    incident_date: date,
    amount: Decimal,
    fir_number: str | None,
    today: date,
) -> PolicyTermSnapshot:
    """All submission rules that depend only on the claim and the policy snapshot.
    Returns the term covering the incident."""
    if policy.status != "ACTIVE":  # BR-CLM-01
        raise rule("POLICY_NOT_ACTIVE", f"Policy is {policy.status}; claims need an active policy")
    if incident_date > today:
        raise rule("INCIDENT_IN_FUTURE", "Incident date cannot be in the future")
    if incident_date < today - timedelta(days=REPORTING_WINDOW_DAYS):  # BR-CLM-04
        raise rule(
            "LATE_REPORTING",
            f"Claims must be reported within {REPORTING_WINDOW_DAYS} days of the incident",
        )
    term = policy.term_covering(incident_date)
    if term is None:  # BR-CLM-01
        raise rule("INCIDENT_OUTSIDE_COVER", "Incident date is not within the policy period")
    if policy.coverage_type == "THIRD_PARTY_ONLY" and claim_type != ClaimType.THIRD_PARTY:
        raise rule(  # BR-CLM-07
            "COVERAGE_NOT_APPLICABLE", "A third-party-only policy covers only THIRD_PARTY claims"
        )
    cap = THIRD_PARTY_CAP if claim_type == ClaimType.THIRD_PARTY else term.idv
    if amount > cap:  # BR-CLM-03
        raise rule("AMOUNT_EXCEEDS_COVER", f"Claimed amount exceeds the cover limit of {cap:.2f}")
    if fir_required(claim_type, amount) and not fir_number:
        raise rule("FIR_REQUIRED", "An FIR number is required for this claim")
    return term
