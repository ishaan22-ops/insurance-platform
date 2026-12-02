from datetime import date
from typing import Protocol

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.domain import PolicyStatus
from app.models import Policy, PolicyTerm


class PolicyRepository(Protocol):
    def get(self, policy_id: str) -> Policy | None: ...
    def number_exists(self, policy_number: str) -> bool: ...
    def live_for_vehicle(
        self, registration_number: str, on_or_after: date, exclude_id: str | None = None
    ) -> Policy | None: ...
    def list(
        self, customer_id: str | None, status: PolicyStatus | None, today: date
    ) -> list[Policy]: ...
    def add(self, policy: Policy) -> Policy: ...
    def save(self, policy: Policy) -> Policy: ...


def _latest_end():
    return (
        select(PolicyTerm.policy_id, func.max(PolicyTerm.end_date).label("end_date"))
        .group_by(PolicyTerm.policy_id)
        .subquery()
    )


class SqlPolicyRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, policy_id: str) -> Policy | None:
        return self.session.get(Policy, policy_id)

    def number_exists(self, policy_number: str) -> bool:
        stmt = select(Policy.id).where(Policy.policy_number == policy_number)
        return self.session.scalar(stmt) is not None

    def live_for_vehicle(
        self, registration_number: str, on_or_after: date, exclude_id: str | None = None
    ) -> Policy | None:
        latest = _latest_end()
        stmt = (
            select(Policy)
            .join(latest, latest.c.policy_id == Policy.id)
            .where(
                Policy.registration_number == registration_number,
                Policy.status == PolicyStatus.ACTIVE.value,
                latest.c.end_date >= on_or_after,
            )
        )
        if exclude_id:
            stmt = stmt.where(Policy.id != exclude_id)
        return self.session.scalars(stmt).first()

    def list(
        self, customer_id: str | None, status: PolicyStatus | None, today: date
    ) -> list[Policy]:
        latest = _latest_end()
        stmt: Select = select(Policy).join(latest, latest.c.policy_id == Policy.id)
        if customer_id is not None:
            stmt = stmt.where(Policy.customer_id == customer_id)
        # Effective status (BR-POL-04) evaluated in SQL so filtering scales.
        if status == PolicyStatus.CANCELLED:
            stmt = stmt.where(Policy.status == PolicyStatus.CANCELLED.value)
        elif status == PolicyStatus.ACTIVE:
            stmt = stmt.where(
                Policy.status == PolicyStatus.ACTIVE.value, latest.c.end_date >= today
            )
        elif status == PolicyStatus.EXPIRED:
            stmt = stmt.where(Policy.status == PolicyStatus.ACTIVE.value, latest.c.end_date < today)
        return list(self.session.scalars(stmt.order_by(Policy.created_at.desc(), Policy.id)))

    def add(self, policy: Policy) -> Policy:
        self.session.add(policy)
        self.session.commit()
        return policy

    def save(self, policy: Policy) -> Policy:
        self.session.add(policy)
        self.session.commit()
        return policy
