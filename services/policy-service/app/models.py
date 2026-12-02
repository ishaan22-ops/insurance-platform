"""ORM schema. Mirrors specs/database-schema.md."""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from insurance_common.db import Money, UTCDateTime


class Policy(Base):
    __tablename__ = "policies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    policy_number: Mapped[str] = mapped_column(String(20), unique=True)
    customer_id: Mapped[str] = mapped_column(String(36), index=True)
    status: Mapped[str] = mapped_column(String(16))
    coverage_type: Mapped[str] = mapped_column(String(20))
    registration_number: Mapped[str] = mapped_column(String(12), index=True)
    vehicle_type: Mapped[str] = mapped_column(String(16))
    make: Mapped[str] = mapped_column(String(50))
    model: Mapped[str] = mapped_column(String(50))
    manufacture_year: Mapped[int] = mapped_column(Integer)
    engine_cc: Mapped[int] = mapped_column(Integer)
    ex_showroom_price: Mapped[Decimal] = mapped_column(Money)
    claim_free_years: Mapped[int] = mapped_column(Integer)
    cancelled_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    cancellation_reason: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime)

    terms: Mapped[list["PolicyTerm"]] = relationship(
        back_populates="policy",
        order_by="PolicyTerm.term_number",
        lazy="selectin",
        cascade="all, delete-orphan",
    )

    @property
    def latest_term(self) -> "PolicyTerm":
        return self.terms[-1]


class PolicyTerm(Base):
    __tablename__ = "policy_terms"
    __table_args__ = (UniqueConstraint("policy_id", "term_number"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    policy_id: Mapped[str] = mapped_column(ForeignKey("policies.id"))
    term_number: Mapped[int] = mapped_column(Integer)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    idv: Mapped[Decimal] = mapped_column(Money)
    own_damage_premium: Mapped[Decimal] = mapped_column(Money)
    ncb_percent: Mapped[int] = mapped_column(Integer)
    ncb_discount: Mapped[Decimal] = mapped_column(Money)
    third_party_premium: Mapped[Decimal] = mapped_column(Money)
    net_premium: Mapped[Decimal] = mapped_column(Money)
    gst: Mapped[Decimal] = mapped_column(Money)
    total_premium: Mapped[Decimal] = mapped_column(Money)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)

    policy: Mapped[Policy] = relationship(back_populates="terms")
