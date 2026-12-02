"""Request/response contract. Mirrors specs/api-spec.md."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
)

from app.domain import CoverageType, PolicyStatus, Premium, VehicleType, normalise_registration
from app.models import Policy, PolicyTerm
from insurance_common.api_types import MoneyOut

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
Registration = Annotated[str, Field(max_length=20), AfterValidator(normalise_registration)]


class VehicleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    registration_number: Registration
    vehicle_type: VehicleType
    make: Name
    model: Name
    manufacture_year: int = Field(ge=1980, le=2100)
    engine_cc: int = Field(ge=50, le=8000)
    ex_showroom_price: Decimal = Field(ge=30_000, le=10_000_000, decimal_places=2)


class QuoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vehicle: VehicleIn
    coverage_type: CoverageType
    claim_free_years: int = Field(default=0, ge=0, le=50)
    start_date: date | None = None


class CancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


class PremiumOut(BaseModel):
    idv: MoneyOut
    own_damage_premium: MoneyOut
    ncb_percent: int
    ncb_discount: MoneyOut
    third_party_premium: MoneyOut
    net_premium: MoneyOut
    gst: MoneyOut
    total_premium: MoneyOut

    @classmethod
    def of(cls, p: Premium | PolicyTerm) -> "PremiumOut":
        return cls(**{name: getattr(p, name) for name in cls.model_fields})


class QuoteResponse(BaseModel):
    coverage_type: CoverageType
    start_date: date
    end_date: date
    vehicle_age: int
    premium: PremiumOut


class VehicleOut(BaseModel):
    registration_number: str
    vehicle_type: VehicleType
    make: str
    model: str
    manufacture_year: int
    engine_cc: int
    ex_showroom_price: MoneyOut


class TermOut(BaseModel):
    term_number: int
    start_date: date
    end_date: date
    premium: PremiumOut


class PolicyResponse(BaseModel):
    id: str
    policy_number: str
    customer_id: str
    status: PolicyStatus
    coverage_type: CoverageType
    vehicle: VehicleOut
    claim_free_years: int
    start_date: date
    end_date: date
    idv: MoneyOut
    premium: PremiumOut
    terms: list[TermOut]
    cancelled_at: datetime | None
    cancellation_reason: str | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, p: Policy, status: PolicyStatus) -> "PolicyResponse":
        latest = p.latest_term
        return cls(
            id=p.id,
            policy_number=p.policy_number,
            customer_id=p.customer_id,
            status=status,
            coverage_type=CoverageType(p.coverage_type),
            vehicle=VehicleOut(
                registration_number=p.registration_number,
                vehicle_type=VehicleType(p.vehicle_type),
                make=p.make,
                model=p.model,
                manufacture_year=p.manufacture_year,
                engine_cc=p.engine_cc,
                ex_showroom_price=p.ex_showroom_price,
            ),
            claim_free_years=p.claim_free_years,
            start_date=latest.start_date,
            end_date=latest.end_date,
            idv=latest.idv,
            premium=PremiumOut.of(latest),
            terms=[
                TermOut(
                    term_number=t.term_number,
                    start_date=t.start_date,
                    end_date=t.end_date,
                    premium=PremiumOut.of(t),
                )
                for t in p.terms
            ],
            cancelled_at=p.cancelled_at,
            cancellation_reason=p.cancellation_reason,
            created_at=p.created_at,
            updated_at=p.updated_at,
        )


class PolicyList(BaseModel):
    items: list[PolicyResponse]
