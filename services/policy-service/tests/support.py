"""Shared test helpers."""

from datetime import UTC, datetime, timedelta

# 2026-12-01 10:00 IST
NOW = datetime(2026, 12, 1, 4, 30, tzinfo=UTC)


class FakeClock:
    def __init__(self, now: datetime = NOW) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: float) -> None:
        self.now += timedelta(**kwargs)


def quote_payload(**overrides) -> dict:
    vehicle = {
        "registration_number": "MH12AB1234",
        "vehicle_type": "PRIVATE_CAR",
        "make": "Maruti",
        "model": "Baleno",
        "manufacture_year": 2024,
        "engine_cc": 1197,
        "ex_showroom_price": "700000",
    }
    vehicle.update(overrides.pop("vehicle", {}))
    payload = {"vehicle": vehicle, "coverage_type": "COMPREHENSIVE", "claim_free_years": 1}
    payload.update(overrides)
    return payload
