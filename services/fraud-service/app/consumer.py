"""Event consumer process: python -m app.consumer (EVENT_BUS=sqlite or rabbitmq).

Consumes claim.submitted and document.validated into queue `fraud-service.events`.
"""

from datetime import UTC, datetime
from types import SimpleNamespace

from app.api import build_service
from app.config import Settings, get_settings
from app.database import Base
from app.main import build_narrative_index
from insurance_common.bus import consume, publisher_for
from insurance_common.db import make_engine, make_session_factory
from insurance_common.events import Event, EventPublisher
from insurance_common.llm import LLMClient, build_llm_client
from insurance_common.logging import configure_logging

QUEUE = "fraud-service.events"
ROUTING_KEYS = ["claim.submitted", "document.validated"]


def make_handler(
    settings: Settings,
    publisher: EventPublisher,
    session_factory,
    llm: LLMClient | None,
    narrative_index=None,
):
    state = SimpleNamespace(
        settings=settings,
        publisher=publisher,
        clock=lambda: datetime.now(UTC),
        llm=llm,
        narrative_index=narrative_index,
    )

    def handle(event: Event) -> None:
        with session_factory() as session:
            build_service(state, session).handle_event(event)

    return handle


def main() -> None:  # pragma: no cover - wiring for a live bus
    settings = get_settings()
    configure_logging(settings.service_name, settings.log_level)
    engine = make_engine(settings.database_url)
    Base.metadata.create_all(engine)
    handler = make_handler(
        settings,
        publisher_for(settings),
        make_session_factory(engine),
        build_llm_client(settings),
        build_narrative_index(settings),
    )
    consume(settings, QUEUE, ROUTING_KEYS, handler)


if __name__ == "__main__":
    main()
