"""Shared test helpers."""

from datetime import UTC, datetime, timedelta

from insurance_common.events import Event

NOW = datetime(2026, 12, 1, 4, 30, tzinfo=UTC)  # 10:00 IST


class FakeClock:
    def __init__(self, now: datetime = NOW) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: float) -> None:
        self.now += timedelta(**kwargs)


def claim_data(claim_id: str = "clm-1", **overrides) -> dict:
    data = {
        "claim_id": claim_id,
        "claim_number": "CLM-2026-000001",
        "customer_id": "cust-1",
        "policy_id": "pol-1",
        "vehicle_registration_number": "MH12AB1234",
        "claim_type": "OWN_DAMAGE",
        "claimed_amount": "18000.00",
        "incident_date": "2026-11-29",
        "incident_time": "14:10",
        "witness_count": 2,
        "fir_provided": False,
        "description": "Rear-ended at a signal, bumper broken.",
        "policy_term_start_date": "2026-05-01",
        "idv": "600000.00",
    }
    data.update(overrides)
    return data


def submitted(
    claim_id: str = "clm-1", occurred_at: datetime = NOW, event_id: str | None = None, **overrides
) -> Event:
    extra = {"event_id": event_id} if event_id else {}
    return Event(
        event_type="claim.submitted",
        producer="claim-service",
        occurred_at=occurred_at,
        data=claim_data(claim_id, **overrides),
        **extra,
    )


def doc_validated(claim_id: str = "clm-1", duplicate_count: int = 1) -> Event:
    return Event(
        event_type="document.validated",
        producer="document-service",
        data={
            "document_id": "d1",
            "claim_id": claim_id,
            "document_type": "FIR",
            "is_valid": True,
            "issues": [],
            "duplicate_count": duplicate_count,
        },
    )
