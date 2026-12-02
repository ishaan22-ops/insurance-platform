"""Index maintenance for the narrative-index consumer (BR-FRS-12, 13, 17)."""

import logging
from collections.abc import Callable, Iterable
from datetime import datetime

from pydantic import BaseModel, ValidationError

from app.narratives.sanitize import sanitize
from app.narratives.store import NarrativeEntry, NarrativeStore
from app.narratives.vectorizer import VERSION, vectorize
from app.repository import FraudRepository
from insurance_common.events import Event

logger = logging.getLogger(__name__)

TERMINAL_OUTCOMES = {"APPROVED", "REJECTED"}


class _Submitted(BaseModel):
    claim_id: str
    claim_type: str
    description: str | None = None


class _StatusChanged(BaseModel):
    claim_id: str
    to_status: str
    # `reason` is deliberately not modelled: it is never stored (skill.md §12.1).


class NarrativeIndexer:
    def __init__(
        self,
        repo: FraudRepository,
        store: NarrativeStore,
        clock: Callable[[], datetime],
        version: str = VERSION,
    ) -> None:
        self.repo = repo
        self.store = store
        self.clock = clock
        self.version = version

    def handle_event(self, event: Event) -> None:
        handlers = {
            "claim.submitted": self._on_submitted,
            "claim.status_changed": self._on_status_changed,
        }
        handler = handlers.get(event.event_type)
        if handler is None:
            return
        if self.repo.index_event_processed(event.event_id):
            logger.info("duplicate index event ignored", extra={"event_id": event.event_id})
            return
        handler(event)  # StoreUnavailable propagates: the consumer retries, then dead-letters
        self.repo.mark_index_event(event.event_id, event.event_type, self.clock())
        self.repo.commit()

    def _on_submitted(self, event: Event) -> None:
        data = _parse(_Submitted, event.data)
        self.index(data.claim_id, data.claim_type, data.description)

    def _on_status_changed(self, event: Event) -> None:
        data = _parse(_StatusChanged, event.data)
        if data.to_status not in TERMINAL_OUTCOMES:
            return
        entry = self.store.get(self.version, data.claim_id)
        if entry is None:
            self.repo.upsert_pending_outcome(data.claim_id, data.to_status, event.occurred_at)
            return
        if entry.outcome != data.to_status:
            self.store.put(entry.with_outcome(data.to_status, self.clock()))

    def index(self, claim_id: str, claim_type: str, description: str | None) -> bool:
        """Upsert one claim's entry. Returns False when the narrative is deliberately skipped."""
        sanitized = sanitize(description)
        if sanitized.text is None:
            logger.info(
                "narrative not indexed",
                extra={"claim_id": claim_id, "skip_reason": sanitized.skip_reason},
            )
            return False
        now = self.clock()
        existing = self.store.get(self.version, claim_id)
        pending = self.repo.pending_outcome(claim_id)
        outcome = pending.outcome if pending else (existing.outcome if existing else None)
        vector = vectorize(sanitized.text)
        self.store.put(
            NarrativeEntry(
                claim_id=claim_id,
                vectorizer_version=self.version,
                narrative=sanitized.text,
                claim_type=claim_type,
                outcome=outcome,
                indices=vector.indices,
                values=vector.values,
                indexed_at=existing.indexed_at if existing else now,
                updated_at=now,
            )
        )
        if pending:
            self.repo.delete_pending_outcome(claim_id)
        return True

    def backfill(self, snapshots: Iterable[tuple[str, dict]]) -> dict[str, int]:
        """BR-FRS-17: index stored snapshots. Upserts, so running it twice changes nothing."""
        counts = {"indexed": 0, "skipped": 0}
        for claim_id, facts in snapshots:
            data = _parse(_Submitted, facts)
            counts[
                "indexed" if self.index(claim_id, data.claim_type, data.description) else "skipped"
            ] += 1
        self.repo.commit()
        return counts


def _parse(model: type[BaseModel], raw: dict):
    try:
        return model.model_validate(raw)
    except ValidationError as exc:
        raise ValueError(f"malformed {model.__name__} payload") from exc
