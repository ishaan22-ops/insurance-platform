"""Unit tests for insurance_common.config / db / web."""

from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import Integer, String, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from insurance_common.auth import DEFAULT_DEV_SECRET
from insurance_common.config import ServiceSettings
from insurance_common.db import Money, UTCDateTime, make_engine, make_session_factory
from insurance_common.events import InMemoryPublisher
from insurance_common.web import create_service_app

pytestmark = pytest.mark.unit


class Base(DeclarativeBase):
    pass


class Row(Base):
    __tablename__ = "rows"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(10), default="x")
    amount: Mapped[Decimal | None] = mapped_column(Money)
    at: Mapped[datetime | None] = mapped_column(UTCDateTime)


@pytest.fixture
def session(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'infra.db'}")
    Base.metadata.create_all(engine)
    with make_session_factory(engine)() as s:
        yield s
    engine.dispose()


@pytest.mark.parametrize("amount", ["0.00", "0.01", "21386.13", "99999999.99", "100"])
def test_money_round_trips_exactly(session, amount):
    session.add(Row(id=1, amount=Decimal(amount)))
    session.commit()
    session.expire_all()
    stored = session.scalar(select(Row.amount))
    assert stored == Decimal(amount)
    assert str(stored) == f"{Decimal(amount):.2f}"


def test_money_rejects_sub_paise(session):
    session.add(Row(id=1, amount=Decimal("1.005")))
    with pytest.raises(Exception, match="2 decimal places"):
        session.commit()


def test_utc_datetime_returns_aware_utc(session):
    ist = timezone(timedelta(hours=5, minutes=30))
    session.add(Row(id=1, at=datetime(2026, 12, 1, 10, 0, tzinfo=ist), amount=None))
    session.commit()
    session.expire_all()
    assert session.scalar(select(Row.at)) == datetime(2026, 12, 1, 4, 30, tzinfo=UTC)


def test_settings_prod_guard():
    with pytest.raises(ValidationError):
        ServiceSettings(service_name="s", database_url="sqlite://", env="prod")
    with pytest.raises(ValidationError):
        ServiceSettings(
            service_name="s", database_url="sqlite://", env="prod", jwt_secret=DEFAULT_DEV_SECRET
        )
    ok = ServiceSettings(
        service_name="s", database_url="sqlite://", env="prod", jwt_secret="k" * 32
    )
    assert ok.jwt.secret == "k" * 32


def test_service_app_shell(tmp_path):
    settings = ServiceSettings(
        service_name="demo-service", database_url=f"sqlite:///{tmp_path / 'd.db'}"
    )
    publisher = InMemoryPublisher()
    app = create_service_app(settings, Base, publisher=publisher)
    assert app.state.publisher is publisher
    assert app.state.clock().tzinfo is UTC
    with TestClient(app) as client:
        response = client.get("/health")
        assert response.json() == {"status": "ok", "service": "demo-service"}
        assert "X-Correlation-ID" in response.headers
        assert client.get("/docs").status_code == 200
    app.state.engine.dispose()


def test_service_app_hides_docs_in_prod(tmp_path):
    settings = ServiceSettings(
        service_name="demo",
        database_url=f"sqlite:///{tmp_path / 'p.db'}",
        env="prod",
        jwt_secret="k" * 32,
    )
    app = create_service_app(settings, Base, publisher=InMemoryPublisher())
    with TestClient(app) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404
    app.state.engine.dispose()
