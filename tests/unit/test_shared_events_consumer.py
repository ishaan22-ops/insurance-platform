"""insurance_common: consumer decision logic, correlation scope, time and money helpers."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from pydantic import BaseModel

from insurance_common.api_types import MoneyOut, money_str
from insurance_common.errors import ServiceUnavailableError
from insurance_common.events import MAX_ATTEMPTS, Event, Outcome, process_message
from insurance_common.logging import correlation_scope, get_correlation_id
from insurance_common.time import business_date

pytestmark = pytest.mark.unit


def body(**kwargs) -> bytes:
    return (
        Event(event_type="x.happened", producer="p", data={}, **kwargs).model_dump_json().encode()
    )


def test_successful_handling_acks_with_event_correlation_id():
    seen = []

    def handle(event):
        seen.append((event.event_type, get_correlation_id()))

    assert process_message(handle, body(correlation_id="corr-7"), attempt=1) == Outcome.ACK
    assert seen == [("x.happened", "corr-7")]
    assert get_correlation_id() is None  # restored afterwards


@pytest.mark.parametrize(
    ("attempt", "outcome"),
    [(1, Outcome.RETRY), (MAX_ATTEMPTS - 1, Outcome.RETRY), (MAX_ATTEMPTS, Outcome.DEAD_LETTER)],
)
def test_failures_retry_then_dead_letter(attempt, outcome, caplog):
    def boom(event):
        raise RuntimeError("db down")

    assert process_message(boom, body(), attempt) == outcome
    assert any(r.message == "event handling failed" and r.exc_info for r in caplog.records)


@pytest.mark.parametrize("raw", [b"not json", b"{}", b'{"event_type": "x"}'])
def test_undecodable_messages_dead_letter_immediately(raw):
    called = []
    assert process_message(called.append, raw, attempt=1) == Outcome.DEAD_LETTER
    assert called == []


def test_correlation_scope_nests_and_restores():
    with correlation_scope("outer"):
        with correlation_scope("inner"):
            assert get_correlation_id() == "inner"
        assert get_correlation_id() == "outer"
    assert get_correlation_id() is None


def test_business_date_is_ist():
    assert business_date(datetime(2026, 11, 30, 18, 29, tzinfo=UTC)) == date(2026, 11, 30)
    assert business_date(datetime(2026, 11, 30, 18, 30, tzinfo=UTC)) == date(2026, 12, 1)


def test_money_serialisation():
    class M(BaseModel):
        amount: MoneyOut

    assert M(amount=Decimal("5")).model_dump(mode="json") == {"amount": "5.00"}
    assert money_str(Decimal("21386.1")) == "21386.10"


def test_service_unavailable_is_503():
    err = ServiceUnavailableError("down")
    assert (err.status_code, err.code) == (503, "SERVICE_UNAVAILABLE")
