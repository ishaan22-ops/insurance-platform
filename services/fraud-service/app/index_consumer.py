"""Narrative-index consumer process: python -m app.index_consumer (skill.md §12.1, ADR-015).

Queue `fraud-service.narrative-index`, bound to claim.submitted and claim.status_changed. A
separate process from `app.consumer`, so a storage outage retries or dead-letters index work
only and never delays assessments. With RAG_ENABLED=false it acknowledges events and keeps
nothing.
"""

import logging
from collections.abc import Callable
from datetime import UTC, datetime

from app.config import Settings, get_settings
from app.database import Base
from app.narratives.indexer import NarrativeIndexer
from app.narratives.store import BlobNarrativeStore, NarrativeStore, build_store
from app.repository import SqlFraudRepository
from insurance_common.bus import consume
from insurance_common.db import make_engine, make_session_factory
from insurance_common.events import Event
from insurance_common.logging import configure_logging

logger = logging.getLogger(__name__)

QUEUE = "fraud-service.narrative-index"
ROUTING_KEYS = ["claim.submitted", "claim.status_changed"]


def make_handler(
    settings: Settings,
    session_factory,
    store: NarrativeStore | None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> Callable[[Event], None]:
    def handle(event: Event) -> None:
        if not settings.rag_enabled or store is None:
            return  # acknowledged, nothing retained (skill.md §12.1)
        with session_factory() as session:
            NarrativeIndexer(SqlFraudRepository(session), store, clock).handle_event(event)

    return handle


def main() -> None:  # pragma: no cover - wiring for a live bus
    settings = get_settings()
    configure_logging(f"{settings.service_name}-index", settings.log_level)
    engine = make_engine(settings.database_url)
    Base.metadata.create_all(engine)
    store = build_store(settings) if settings.rag_enabled else None
    if isinstance(store, BlobNarrativeStore):
        store.ensure_container()
    logger.info(
        "narrative index consumer starting",
        extra={"rag_enabled": settings.rag_enabled, "store": settings.narrative_store},
    )
    consume(
        settings, QUEUE, ROUTING_KEYS, make_handler(settings, make_session_factory(engine), store)
    )


if __name__ == "__main__":
    main()
