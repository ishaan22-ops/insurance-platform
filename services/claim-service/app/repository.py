from datetime import date, datetime
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain import OPEN_STATUSES, ClaimStatus
from app.models import Claim, ClaimDocument, ProcessedEvent


class ClaimRepository(Protocol):
    def get(self, claim_id: str) -> Claim | None: ...
    def number_exists(self, claim_number: str) -> bool: ...
    def find_open_duplicate(
        self, policy_id: str, incident_date: date, claim_type: str
    ) -> Claim | None: ...
    def list(self, customer_id: str | None, status: ClaimStatus | None) -> list[Claim]: ...
    def get_document(self, document_id: str) -> ClaimDocument | None: ...
    def is_processed(self, event_id: str) -> bool: ...
    def mark_processed(self, event_id: str, event_type: str, at: datetime) -> None: ...
    def add(self, claim: Claim) -> Claim: ...
    def commit(self) -> None: ...


class SqlClaimRepository:
    """Writes are staged on the session and become durable on `add`/`commit`, so an event's
    effect and its processed marker commit atomically (BR-CLM-16)."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, claim_id: str) -> Claim | None:
        return self.session.get(Claim, claim_id)

    def number_exists(self, claim_number: str) -> bool:
        stmt = select(Claim.id).where(Claim.claim_number == claim_number)
        return self.session.scalar(stmt) is not None

    def find_open_duplicate(
        self, policy_id: str, incident_date: date, claim_type: str
    ) -> Claim | None:
        stmt = select(Claim).where(
            Claim.policy_id == policy_id,
            Claim.incident_date == incident_date,
            Claim.claim_type == claim_type,
            Claim.status.in_([s.value for s in OPEN_STATUSES]),
        )
        return self.session.scalars(stmt).first()

    def list(self, customer_id: str | None, status: ClaimStatus | None) -> list[Claim]:
        stmt = select(Claim)
        if customer_id is not None:
            stmt = stmt.where(Claim.customer_id == customer_id)
        if status is not None:
            stmt = stmt.where(Claim.status == status.value)
        return list(self.session.scalars(stmt.order_by(Claim.created_at.desc(), Claim.id)))

    def get_document(self, document_id: str) -> ClaimDocument | None:
        return self.session.get(ClaimDocument, document_id)

    def is_processed(self, event_id: str) -> bool:
        return self.session.get(ProcessedEvent, event_id) is not None

    def mark_processed(self, event_id: str, event_type: str, at: datetime) -> None:
        self.session.add(ProcessedEvent(event_id=event_id, event_type=event_type, processed_at=at))

    def add(self, claim: Claim) -> Claim:
        self.session.add(claim)
        self.session.commit()
        return claim

    def commit(self) -> None:
        self.session.commit()
