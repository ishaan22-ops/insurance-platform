"""Event envelope and publishers (skill.md §9, docs/event-flow.md)."""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Protocol

from pydantic import BaseModel, Field

from insurance_common.logging import correlation_scope, get_correlation_id

EXCHANGE = "insurance.events"
DEAD_LETTER_EXCHANGE = "insurance.events.dlx"
DEAD_LETTER_QUEUE = "insurance.events.dlq"
MAX_ATTEMPTS = 3
RETRY_HEADER = "x-attempt"

logger = logging.getLogger(__name__)


class Event(BaseModel):
    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    event_type: str
    version: int = 1
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    producer: str
    correlation_id: str | None = Field(default_factory=get_correlation_id)
    data: dict[str, Any]


class EventPublisher(Protocol):
    def publish(self, event: Event) -> None: ...


class InMemoryPublisher:
    """Default for dev/tests (EVENT_BUS=memory). Keeps published events for inspection."""

    def __init__(self) -> None:
        self.events: list[Event] = []

    def publish(self, event: Event) -> None:
        self.events.append(event)

    def of_type(self, event_type: str) -> list[Event]:
        return [e for e in self.events if e.event_type == event_type]


class RabbitMQPublisher:
    """Publishes to the durable topic exchange with persistent messages and publisher confirms.

    A short-lived connection per publish keeps this thread-safe under FastAPI's threadpool;
    publish volume per service is low enough that this is not a bottleneck.
    """

    def __init__(self, url: str, exchange: str = EXCHANGE) -> None:
        self.url = url
        self.exchange = exchange

    def publish(self, event: Event) -> None:
        import pika

        params = pika.URLParameters(self.url)
        params.socket_timeout = 3
        params.blocked_connection_timeout = 3
        with pika.BlockingConnection(params) as connection:
            channel = connection.channel()
            channel.confirm_delivery()
            channel.exchange_declare(self.exchange, exchange_type="topic", durable=True)
            channel.basic_publish(
                exchange=self.exchange,
                routing_key=event.event_type,
                body=event.model_dump_json().encode(),
                properties=pika.BasicProperties(
                    content_type="application/json",
                    delivery_mode=2,
                    message_id=event.event_id,
                    correlation_id=event.correlation_id,
                    type=event.event_type,
                ),
            )


def publish_safely(publisher: EventPublisher, event: Event) -> bool:
    """Publish after commit; a broker outage must not fail the request (ADR-004)."""
    try:
        publisher.publish(event)
    except Exception:
        logger.exception(
            "event publish failed",
            extra={"event": event.event_type, "event_id": event.event_id},
        )
        return False
    logger.info("event published", extra={"event": event.event_type, "event_id": event.event_id})
    return True


def decode_event(body: bytes) -> Event:
    return Event.model_validate(json.loads(body))


# --- consuming -----------------------------------------------------------------------


class Outcome(StrEnum):
    ACK = "ack"
    RETRY = "retry"
    DEAD_LETTER = "dead_letter"


def process_message(handle: Callable[[Event], None], body: bytes, attempt: int) -> Outcome:
    """Decide what happens to one delivery. Pure apart from `handle`, so it is unit-testable.

    Undecodable messages go straight to the DLQ; handler failures retry until MAX_ATTEMPTS.
    """
    try:
        event = decode_event(body)
    except Exception:
        logger.exception("undecodable event", extra={"attempt": attempt})
        return Outcome.DEAD_LETTER

    with correlation_scope(event.correlation_id):
        try:
            handle(event)
        except Exception:
            final = attempt >= MAX_ATTEMPTS
            logger.exception(
                "event handling failed",
                extra={
                    "event": event.event_type,
                    "event_id": event.event_id,
                    "attempt": attempt,
                    "dead_lettered": final,
                },
            )
            return Outcome.DEAD_LETTER if final else Outcome.RETRY
    return Outcome.ACK


def run_consumer(
    url: str, queue: str, routing_keys: list[str], handle: Callable[[Event], None]
) -> None:  # pragma: no cover - needs a live broker; decision logic is in process_message
    """Blocking consume loop: durable queue bound to `routing_keys`, at-least-once delivery."""
    import pika

    connection = pika.BlockingConnection(pika.URLParameters(url))
    channel = connection.channel()
    channel.exchange_declare(EXCHANGE, exchange_type="topic", durable=True)
    channel.exchange_declare(DEAD_LETTER_EXCHANGE, exchange_type="fanout", durable=True)
    channel.queue_declare(DEAD_LETTER_QUEUE, durable=True)
    channel.queue_bind(DEAD_LETTER_QUEUE, DEAD_LETTER_EXCHANGE)
    channel.queue_declare(
        queue, durable=True, arguments={"x-dead-letter-exchange": DEAD_LETTER_EXCHANGE}
    )
    for key in routing_keys:
        channel.queue_bind(queue, EXCHANGE, key)
    channel.basic_qos(prefetch_count=10)

    def on_message(ch, method, properties, body):
        attempt = int((properties.headers or {}).get(RETRY_HEADER, 1))
        outcome = process_message(handle, body, attempt)
        if outcome == Outcome.RETRY:
            # Re-publish to this queue only (default exchange), then ack the original.
            ch.basic_publish(
                exchange="",
                routing_key=queue,
                body=body,
                properties=pika.BasicProperties(
                    content_type="application/json",
                    delivery_mode=2,
                    headers={RETRY_HEADER: attempt + 1},
                ),
            )
            ch.basic_ack(method.delivery_tag)
        elif outcome == Outcome.DEAD_LETTER:
            ch.basic_nack(method.delivery_tag, requeue=False)
        else:
            ch.basic_ack(method.delivery_tag)

    channel.basic_consume(queue, on_message)
    logger.info("consumer started", extra={"queue": queue, "routing_keys": routing_keys})
    try:
        channel.start_consuming()
    finally:
        connection.close()
