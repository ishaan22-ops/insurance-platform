from datetime import datetime
from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Assessment,
    AssessmentRetrieval,
    ClaimSnapshot,
    NarrativeIndexEvent,
    PendingClaimOutcome,
    ProcessedEvent,
)


class FraudRepository(Protocol):
    def get_snapshot(self, claim_id: str) -> ClaimSnapshot | None: ...
    def count_prior_claims(
        self, customer_id: str, claim_id: str, since: datetime, until: datetime
    ) -> int: ...
    def add_snapshot(self, snapshot: ClaimSnapshot) -> None: ...
    def assessments(self, claim_id: str) -> list[Assessment]: ...
    def next_version(self, claim_id: str) -> int: ...
    def add_assessment(self, assessment: Assessment) -> None: ...
    def is_processed(self, event_id: str) -> bool: ...
    def mark_processed(self, event_id: str, event_type: str, at: datetime) -> None: ...
    def add_retrieval(self, retrieval: AssessmentRetrieval) -> None: ...
    def customers_of(self, claim_ids: list[str]) -> dict[str, str]: ...
    def snapshots(self) -> list[tuple[str, dict]]: ...
    def index_event_processed(self, event_id: str) -> bool: ...
    def mark_index_event(self, event_id: str, event_type: str, at: datetime) -> None: ...
    def pending_outcome(self, claim_id: str) -> PendingClaimOutcome | None: ...
    def upsert_pending_outcome(self, claim_id: str, outcome: str, at: datetime) -> None: ...
    def delete_pending_outcome(self, claim_id: str) -> None: ...
    def commit(self) -> None: ...


class SqlFraudRepository:
    """Writes stay pending until commit(), so an event's effects and its processed marker are
    atomic (BR-FRS-01)."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def get_snapshot(self, claim_id: str) -> ClaimSnapshot | None:
        return self.session.get(ClaimSnapshot, claim_id)

    def count_prior_claims(
        self, customer_id: str, claim_id: str, since: datetime, until: datetime
    ) -> int:
        stmt = (
            select(func.count())
            .select_from(ClaimSnapshot)
            .where(
                ClaimSnapshot.customer_id == customer_id,
                ClaimSnapshot.claim_id != claim_id,
                ClaimSnapshot.submitted_at >= since,
                ClaimSnapshot.submitted_at < until,
            )
        )
        return self.session.scalar(stmt) or 0

    def add_snapshot(self, snapshot: ClaimSnapshot) -> None:
        self.session.add(snapshot)

    def assessments(self, claim_id: str) -> list[Assessment]:
        stmt = (
            select(Assessment).where(Assessment.claim_id == claim_id).order_by(Assessment.version)
        )
        return list(self.session.scalars(stmt))

    def next_version(self, claim_id: str) -> int:
        stmt = select(func.max(Assessment.version)).where(Assessment.claim_id == claim_id)
        return (self.session.scalar(stmt) or 0) + 1

    def add_assessment(self, assessment: Assessment) -> None:
        self.session.add(assessment)
        self.session.flush()

    def is_processed(self, event_id: str) -> bool:
        return self.session.get(ProcessedEvent, event_id) is not None

    def mark_processed(self, event_id: str, event_type: str, at: datetime) -> None:
        self.session.add(ProcessedEvent(event_id=event_id, event_type=event_type, processed_at=at))

    # --- similar-claim retrieval (BR-FRS-12..17) ---------------------------------------------

    def add_retrieval(self, retrieval: AssessmentRetrieval) -> None:
        self.session.add(retrieval)

    def customers_of(self, claim_ids: list[str]) -> dict[str, str]:
        if not claim_ids:
            return {}
        stmt = select(ClaimSnapshot.claim_id, ClaimSnapshot.customer_id).where(
            ClaimSnapshot.claim_id.in_(claim_ids)
        )
        return {claim_id: customer_id for claim_id, customer_id in self.session.execute(stmt)}

    def snapshots(self) -> list[tuple[str, dict]]:
        stmt = select(ClaimSnapshot.claim_id, ClaimSnapshot.facts).order_by(ClaimSnapshot.claim_id)
        return [(claim_id, facts) for claim_id, facts in self.session.execute(stmt)]

    def index_event_processed(self, event_id: str) -> bool:
        return self.session.get(NarrativeIndexEvent, event_id) is not None

    def mark_index_event(self, event_id: str, event_type: str, at: datetime) -> None:
        self.session.add(
            NarrativeIndexEvent(event_id=event_id, event_type=event_type, processed_at=at)
        )

    def pending_outcome(self, claim_id: str) -> PendingClaimOutcome | None:
        return self.session.get(PendingClaimOutcome, claim_id)

    def upsert_pending_outcome(self, claim_id: str, outcome: str, at: datetime) -> None:
        pending = self.session.get(PendingClaimOutcome, claim_id)
        if pending is None:
            self.session.add(
                PendingClaimOutcome(claim_id=claim_id, outcome=outcome, occurred_at=at)
            )
        elif at >= pending.occurred_at:  # the latest terminal status wins
            pending.outcome, pending.occurred_at = outcome, at

    def delete_pending_outcome(self, claim_id: str) -> None:
        pending = self.session.get(PendingClaimOutcome, claim_id)
        if pending is not None:
            self.session.delete(pending)

    def commit(self) -> None:
        self.session.commit()
