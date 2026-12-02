"""ORM schema. Mirrors specs/database-schema.md."""

from datetime import date, datetime, time
from decimal import Decimal

from sqlalchemy import JSON, Boolean, Date, Float, ForeignKey, Index, Integer, String, Time
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from insurance_common.db import Money, UTCDateTime


class Claim(Base):
    __tablename__ = "claims"
    __table_args__ = (Index("ix_claims_duplicate", "policy_id", "incident_date", "claim_type"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    claim_number: Mapped[str] = mapped_column(String(20), unique=True)
    customer_id: Mapped[str] = mapped_column(String(36), index=True)
    policy_id: Mapped[str] = mapped_column(String(36), index=True)
    policy_number: Mapped[str] = mapped_column(String(20))
    vehicle_registration_number: Mapped[str] = mapped_column(String(12))
    policy_term_start_date: Mapped[date] = mapped_column(Date)
    idv: Mapped[Decimal] = mapped_column(Money)
    claim_type: Mapped[str] = mapped_column(String(20))
    incident_date: Mapped[date] = mapped_column(Date)
    incident_time: Mapped[time | None] = mapped_column(Time)
    witness_count: Mapped[int | None] = mapped_column(Integer)
    incident_location: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(String(2000))
    claimed_amount: Mapped[Decimal] = mapped_column(Money)
    approved_amount: Mapped[Decimal | None] = mapped_column(Money)
    fir_number: Mapped[str | None] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(16))
    fraud_review_status: Mapped[str] = mapped_column(String(20))
    fraud_assessed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    fraud_risk_score: Mapped[float | None] = mapped_column(Float)
    fraud_risk_level: Mapped[str | None] = mapped_column(String(10))
    fraud_source: Mapped[str | None] = mapped_column(String(20))
    category: Mapped[str | None] = mapped_column(String(20))
    severity: Mapped[str | None] = mapped_column(String(20))
    decision_reason: Mapped[str | None] = mapped_column(String(1000))
    fraud_review_notes: Mapped[str | None] = mapped_column(String(1000))
    fraud_reviewed_by: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime)

    history: Mapped[list["StatusHistory"]] = relationship(
        order_by="StatusHistory.id", lazy="selectin", cascade="all, delete-orphan"
    )
    documents: Mapped[list["ClaimDocument"]] = relationship(
        order_by="ClaimDocument.received_at", lazy="selectin", cascade="all, delete-orphan"
    )


class StatusHistory(Base):
    __tablename__ = "claim_status_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"))
    from_status: Mapped[str | None] = mapped_column(String(16))
    to_status: Mapped[str] = mapped_column(String(16))
    actor_id: Mapped[str] = mapped_column(String(36))
    actor_role: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str | None] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)


class ClaimDocument(Base):
    __tablename__ = "claim_documents"

    document_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"))
    document_type: Mapped[str] = mapped_column(String(20))
    is_valid: Mapped[bool] = mapped_column(Boolean)
    issues: Mapped[list[str]] = mapped_column(JSON)
    received_at: Mapped[datetime] = mapped_column(UTCDateTime)


class ProcessedEvent(Base):
    __tablename__ = "processed_events"

    event_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(50))
    processed_at: Mapped[datetime] = mapped_column(UTCDateTime)
