"""Shared test helpers."""

from datetime import UTC, datetime, timedelta

# Low iteration count keeps tests fast; production default is verified in test_passwords.
TEST_ITERATIONS = 1_000
NOW = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)


class FakeClock:
    def __init__(self, now: datetime = NOW) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: float) -> None:
        self.now += timedelta(**kwargs)


def registration_payload(**overrides) -> dict:
    payload = {
        "email": "asha.rao@example.com",
        "password": "Secret123",
        "full_name": "Asha Rao",
        "phone": "9876543210",
        "date_of_birth": "1990-04-15",
        "address": {
            "line1": "12 MG Road",
            "city": "Pune",
            "state": "Maharashtra",
            "pincode": "411001",
        },
        "driving_licence_number": "MH12 2015 0012345",
    }
    payload.update(overrides)
    return payload
