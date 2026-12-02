"""Event consumer process: python -m app.consumer (EVENT_BUS=sqlite or rabbitmq)."""

from datetime import UTC, datetime
from types import SimpleNamespace

from app.api import build_service
from app.config import get_settings
from app.models import Base
from insurance_common.bus import consume
from insurance_common.db import make_engine, make_session_factory
from insurance_common.events import Event
from insurance_common.logging import configure_logging

QUEUE = "notification-service.events"
ROUTING_KEYS = [
    "customer.registered",
    "policy.purchased",
    "policy.cancelled",
    "policy.renewed",
    "claim.submitted",
    "claim.status_changed",
    "fraud.assessed",
]


def make_handler(session_factory):
    state = SimpleNamespace(clock=lambda: datetime.now(UTC))

    def handle(event: Event) -> None:
        with session_factory() as session:
            build_service(state, session).handle_event(event)

    return handle


def main() -> None:  # pragma: no cover - wiring for a live bus
    settings = get_settings()
    configure_logging(settings.service_name, settings.log_level)
    engine = make_engine(settings.database_url)
    Base.metadata.create_all(engine)
    consume(settings, QUEUE, ROUTING_KEYS, make_handler(make_session_factory(engine)))


if __name__ == "__main__":
    main()
