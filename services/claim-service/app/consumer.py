"""Event consumer process: python -m app.consumer (EVENT_BUS=sqlite or rabbitmq).

Consumes fraud.assessed and document.validated into queue `claim-service.events`.
"""

from datetime import UTC, datetime
from types import SimpleNamespace

from app.api import build_service
from app.config import Settings, get_settings
from app.database import Base
from insurance_common.bus import consume, publisher_for
from insurance_common.db import make_engine, make_session_factory
from insurance_common.events import Event, EventPublisher
from insurance_common.logging import configure_logging

QUEUE = "claim-service.events"
ROUTING_KEYS = ["fraud.assessed", "document.validated"]


def make_handler(settings: Settings, publisher: EventPublisher, session_factory):
    """One session per event so a failure never leaks state into the next delivery."""
    state = SimpleNamespace(
        settings=settings,
        publisher=publisher,
        clock=lambda: datetime.now(UTC),
        policy_client=None,  # event handling never calls policy-service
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
    publisher = publisher_for(settings)
    handler = make_handler(settings, publisher, make_session_factory(engine))
    consume(settings, QUEUE, ROUTING_KEYS, handler)


if __name__ == "__main__":
    main()
