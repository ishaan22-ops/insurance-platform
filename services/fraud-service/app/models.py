"""ORM schema. Mirrors specs/database-schema.md."""

from datetime import datetime

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from insurance_common.db import UTCDateTime


class ClaimSnapshot(Base):
    __tablename__ = "claim_snapshots"

    claim_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    customer_id: Mapped[str] = mapped_column(String(36), index=True)
    facts: Mapped[dict] = mapped_column(JSON)
    submitted_at: Mapped[datetime] = mapped_column(UTCDateTime)
    duplicate_document_count: Mapped[int] = mapped_column(Integer, default=0)


class Assessment(Base):
    __tablename__ = "assessments"
    __table_args__ = (UniqueConstraint("claim_id", "version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    claim_id: Mapped[str] = mapped_column(String(36), index=True)
    version: Mapped[int] = mapped_column(Integer)
    risk_score: Mapped[float] = mapped_column(Float)
    risk_level: Mapped[str] = mapped_column(String(10))
    requires_review: Mapped[bool] = mapped_column(Boolean)
    indicators: Mapped[list[dict]] = mapped_column(JSON)
    category: Mapped[str] = mapped_column(String(20))
    severity: Mapped[str] = mapped_column(String(20))
    classification_confidence: Mapped[float] = mapped_column(Float)
    explanation: Mapped[str] = mapped_column(String(2000))
    source: Mapped[str] = mapped_column(String(20))
    classification_source: Mapped[str] = mapped_column(String(20))
    model: Mapped[str | None] = mapped_column(String(50))
    prompt_versions: Mapped[dict] = mapped_column(JSON)
    input_tokens: Mapped[int] = mapped_column(Integer)
    output_tokens: Mapped[int] = mapped_column(Integer)
    cost_usd: Mapped[float] = mapped_column(Float)
    latency_ms: Mapped[float] = mapped_column(Float)
    trigger: Mapped[str] = mapped_column(String(30))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    retrieval: Mapped["AssessmentRetrieval | None"] = relationship(lazy="selectin", uselist=False)


class AssessmentRetrieval(Base):
    """BR-FRS-16. A separate table so existing databases gain it through create_all."""

    __tablename__ = "assessment_retrieval"

    assessment_id: Mapped[int] = mapped_column(ForeignKey("assessments.id"), primary_key=True)
    status: Mapped[str] = mapped_column(String(12))
    vectorizer_version: Mapped[str | None] = mapped_column(String(20))
    candidate_count: Mapped[int] = mapped_column(Integer, default=0)


class ProcessedEvent(Base):
    __tablename__ = "processed_events"

    event_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(50))
    processed_at: Mapped[datetime] = mapped_column(UTCDateTime)


class PendingClaimOutcome(Base):
    """BR-FRS-13: a terminal status that arrived before the claim was indexed."""

    __tablename__ = "pending_claim_outcomes"

    claim_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    outcome: Mapped[str] = mapped_column(String(10))
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime)


class NarrativeIndexEvent(Base):
    """Idempotency for the narrative-index consumer, separate from the assessment consumer's."""

    __tablename__ = "narrative_index_events"

    event_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(50))
    processed_at: Mapped[datetime] = mapped_column(UTCDateTime)
