"""SQLAlchemy plumbing shared by services. Each service still owns its own Base and database."""

from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import Request
from sqlalchemy import BigInteger, DateTime, Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.types import TypeDecorator

TWO_PLACES = Decimal("0.01")


class UTCDateTime(TypeDecorator[datetime]):
    """SQLite drops tzinfo; store naive UTC and always hand back aware datetimes."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect):  # type: ignore[override]
        if value is not None and value.tzinfo is not None:
            value = value.astimezone(UTC).replace(tzinfo=None)
        return value

    def process_result_value(self, value: datetime | None, dialect):  # type: ignore[override]
        return value.replace(tzinfo=UTC) if value is not None else None


class Money(TypeDecorator[Decimal]):
    """Decimal rupees in code, integer paise on disk: exact on every backend (skill.md §6)."""

    impl = BigInteger
    cache_ok = True

    def process_bind_param(self, value: Decimal | None, dialect):  # type: ignore[override]
        if value is None:
            return None
        paise = Decimal(value) * 100
        if paise != paise.to_integral_value():
            raise ValueError(f"{value} has more than 2 decimal places")
        return int(paise)

    def process_result_value(self, value: int | None, dialect):  # type: ignore[override]
        return (Decimal(value) / 100).quantize(TWO_PLACES) if value is not None else None


def make_engine(url: str) -> Engine:
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(url, connect_args=connect_args)


def make_session_factory(engine: Engine) -> sessionmaker:
    return sessionmaker(bind=engine, expire_on_commit=False)


def get_session(request: Request) -> Iterator[Session]:
    """FastAPI dependency; expects `app.state.session_factory`."""
    session = request.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()
