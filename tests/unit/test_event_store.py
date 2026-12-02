"""SQLite dev event bus (ADR-011): publish, routing, offsets, retries, dead letters."""

import pytest

from insurance_common.bus import publisher_for
from insurance_common.config import ServiceSettings
from insurance_common.event_store import (
    SqliteEventConsumer,
    SqliteEventPublisher,
    dead_letters,
)
from insurance_common.events import Event, InMemoryPublisher, RabbitMQPublisher

pytestmark = pytest.mark.unit


def event(event_type: str, n: int = 0) -> Event:
    return Event(event_type=event_type, producer="test", data={"n": n})


@pytest.fixture
def path(tmp_path):
    return tmp_path / "bus" / "events.db"


def consumer(path, keys, handle, name="svc.events"):
    return SqliteEventConsumer(path, name, keys, handle, sleep=lambda s: None)


def test_routing_and_offsets(path):
    publisher = SqliteEventPublisher(path)
    for i, kind in enumerate(["claim.submitted", "policy.purchased", "claim.submitted"]):
        publisher.publish(event(kind, i))
    seen = []
    c = consumer(path, ["claim.submitted"], lambda e: seen.append(e.data["n"]))
    assert c.poll_once() == 2
    assert seen == [0, 2]
    assert c.poll_once() == 0  # offset remembered
    publisher.publish(event("claim.submitted", 3))
    assert c.poll_once() == 1 and seen == [0, 2, 3]


def test_independent_consumers_each_get_every_event(path):
    SqliteEventPublisher(path).publish(event("claim.submitted"))
    a, b = [], []
    consumer(path, ["claim.submitted"], a.append, "a").poll_once()
    consumer(path, ["claim.submitted"], b.append, "b").poll_once()
    assert len(a) == len(b) == 1


def test_transient_failure_is_retried(path):
    SqliteEventPublisher(path).publish(event("x.y"))
    calls = []

    def flaky(e):
        calls.append(1)
        if len(calls) < 2:
            raise RuntimeError("db locked")

    consumer(path, ["x.y"], flaky).poll_once()
    assert len(calls) == 2
    assert dead_letters(path, "svc.events") == []


def test_persistent_failure_is_dead_lettered_and_skipped(path):
    publisher = SqliteEventPublisher(path)
    publisher.publish(event("x.y", 1))
    publisher.publish(event("x.y", 2))
    ok = []

    def handle(e):
        if e.data["n"] == 1:
            raise RuntimeError("bad event")
        ok.append(e.data["n"])

    consumer(path, ["x.y"], handle).poll_once()
    assert ok == [2]  # the bad event doesn't block the queue
    assert [t for _, t in dead_letters(path, "svc.events")] == ["x.y"]


def test_publisher_for_settings(path):
    def settings(bus):
        return ServiceSettings(
            service_name="s", database_url="sqlite://", event_bus=bus, event_store_path=str(path)
        )

    assert isinstance(publisher_for(settings("memory")), InMemoryPublisher)
    assert isinstance(publisher_for(settings("rabbitmq")), RabbitMQPublisher)
    assert isinstance(publisher_for(settings("sqlite")), SqliteEventPublisher)
    with pytest.raises(ValueError):
        settings("kafka")
