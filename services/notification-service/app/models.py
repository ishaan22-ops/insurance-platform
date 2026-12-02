"""ORM schema. Mirrors specs/database-schema.md."""

from datetime import datetime

from sqlalchemy import Boolean, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from insurance_common.db import UTCDateTime


class Base(DeclarativeBase):
    pass


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    recipient_id: Mapped[str] = mapped_column(String(36), index=True)
    category: Mapped[str] = mapped_column(String(50))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(String(1000))
    reference_type: Mapped[str] = mapped_column(String(20))
    reference_id: Mapped[str] = mapped_column(String(36))
    channel: Mapped[str] = mapped_column(String(10), default="IN_APP")
    source_event_id: Mapped[str] = mapped_column(String(36), unique=True)
    read_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)


class ClaimRef(Base):
    __tablename__ = "claim_refs"

    claim_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    claim_number: Mapped[str] = mapped_column(String(20))
    fraud_alerted: Mapped[bool] = mapped_column(Boolean, default=False)


class ProcessedEvent(Base):
    __tablename__ = "processed_events"

    event_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(50))
    processed_at: Mapped[datetime] = mapped_column(UTCDateTime)
