"""Chooses the event bus from settings (`EVENT_BUS`): memory | sqlite | rabbitmq."""

from collections.abc import Callable

from insurance_common.config import ServiceSettings
from insurance_common.event_store import SqliteEventConsumer, SqliteEventPublisher
from insurance_common.events import (
    Event,
    EventPublisher,
    InMemoryPublisher,
    RabbitMQPublisher,
    run_consumer,
)


def publisher_for(settings: ServiceSettings) -> EventPublisher:
    if settings.event_bus == "rabbitmq":
        return RabbitMQPublisher(settings.rabbitmq_url)
    if settings.event_bus == "sqlite":
        return SqliteEventPublisher(settings.event_store_path)
    return InMemoryPublisher()


def consume(
    settings: ServiceSettings, queue: str, routing_keys: list[str], handle: Callable[[Event], None]
) -> None:  # pragma: no cover - blocking loops; their logic is tested separately
    if settings.event_bus == "rabbitmq":
        run_consumer(settings.rabbitmq_url, queue, routing_keys, handle)
    elif settings.event_bus == "sqlite":
        SqliteEventConsumer(settings.event_store_path, queue, routing_keys, handle).run()
    else:
        raise SystemExit("EVENT_BUS=memory has no cross-process consumers; use sqlite or rabbitmq")
