"""ORM schema. Mirrors specs/database-schema.md."""

from datetime import date, datetime

from sqlalchemy import JSON, Date, Float, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from insurance_common.db import UTCDateTime


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("claim_id", "sha256"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    claim_id: Mapped[str] = mapped_column(String(36), index=True)
    customer_id: Mapped[str] = mapped_column(String(36), index=True)
    document_type: Mapped[str] = mapped_column(String(20))
    original_filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(50))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    storage_path: Mapped[str] = mapped_column(String(500))
    claim_incident_date: Mapped[date] = mapped_column(Date)
    claim_vehicle_registration: Mapped[str] = mapped_column(String(12))
    customer_name: Mapped[str | None] = mapped_column(String(100))
    validation_status: Mapped[str] = mapped_column(String(10))
    detected_type: Mapped[str | None] = mapped_column(String(20))
    issues: Mapped[list[str]] = mapped_column(JSON, default=list)
    confidence: Mapped[float | None] = mapped_column(Float)
    validation_source: Mapped[str | None] = mapped_column(String(20))
    validation_explanation: Mapped[str | None] = mapped_column(String(1000))
    duplicate_count: Mapped[int] = mapped_column(Integer)
    uploaded_at: Mapped[datetime] = mapped_column(UTCDateTime)
    validated_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
