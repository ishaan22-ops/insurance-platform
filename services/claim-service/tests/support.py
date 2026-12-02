"""Shared test helpers."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from app.domain import PolicySnapshot, PolicyTermSnapshot
from app.policy_client import PolicyServiceUnavailable

NOW = datetime(2026, 12, 1, 4, 30, tzinfo=UTC)  # 10:00 IST
TODAY = date(2026, 12, 1)


class FakeClock:
    def __init__(self, now: datetime = NOW) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: float) -> None:
        self.now += timedelta(**kwargs)


def make_policy(
    customer_id: str = "cust-1",
    policy_id: str = "pol-1",
    status: str = "ACTIVE",
    coverage: str = "COMPREHENSIVE",
    start: date = date(2026, 6, 1),
    idv: str = "560000.00",
    extra_terms: list[PolicyTermSnapshot] | None = None,
) -> PolicySnapshot:
    first = PolicyTermSnapshot(start, start + timedelta(days=364), Decimal(idv))
    return PolicySnapshot(
        id=policy_id,
        policy_number=f"MOT-2026-{abs(hash(policy_id)) % 1_000_000:06d}",
        customer_id=customer_id,
        registration_number="MH12AB1234",
        status=status,
        coverage_type=coverage,
        terms=[first, *(extra_terms or [])],
    )


class FakePolicyClient:
    def __init__(self, *policies: PolicySnapshot) -> None:
        self.policies = {p.id: p for p in policies}
        self.unavailable = False
        self.calls: list[tuple[str, str]] = []

    def get_policy(self, policy_id: str, bearer_token: str) -> PolicySnapshot | None:
        self.calls.append((policy_id, bearer_token))
        if self.unavailable:
            raise PolicyServiceUnavailable()
        return self.policies.get(policy_id)


def submission(**overrides) -> dict:
    payload = {
        "policy_id": "pol-1",
        "claim_type": "OWN_DAMAGE",
        "incident_date": "2026-11-28",
        "incident_location": "FC Road, Pune",
        "description": "Rear-ended at a signal; bumper and tail lamp broken.",
        "claimed_amount": "45000",
    }
    payload.update(overrides)
    return payload


def fraud_event_data(
    claim_id: str, score: float = 0.2, requires_review: bool = False, **extra
) -> dict:
    return {
        "claim_id": claim_id,
        "risk_score": score,
        "risk_level": "HIGH" if score >= 0.7 else "LOW",
        "requires_review": requires_review,
        "category": "COLLISION",
        "severity": "LOW",
        "source": "rules_fallback",
        **extra,
    }


def document_event_data(
    claim_id: str, document_id: str = "doc-1", document_type: str = "FIR", is_valid: bool = True
) -> dict:
    return {
        "document_id": document_id,
        "claim_id": claim_id,
        "document_type": document_type,
        "is_valid": is_valid,
        "issues": [] if is_valid else ["UNREADABLE"],
    }
