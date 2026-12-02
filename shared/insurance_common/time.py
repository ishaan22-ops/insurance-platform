"""Business-date helpers. Policy and claim dates are calendar dates in IST."""

from datetime import date, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))  # India has no DST


def business_date(now: datetime) -> date:
    return now.astimezone(IST).date()
