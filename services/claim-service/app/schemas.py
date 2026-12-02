"""Request/response contract. Mirrors specs/api-spec.md."""

from datetime import date, datetime, time
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.domain import ClaimStatus, ClaimType, FraudReviewStatus, ReviewOutcome
from app.models import Claim, StatusHistory
from insurance_common.api_types import MoneyOut


def _text(min_length: int, max_length: int):
    return Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=min_length, max_length=max_length),
    ]


Amount = Annotated[Decimal, Field(gt=0, le=10_000_000, decimal_places=2)]


class ClaimSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")

    policy_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9-]{1,36}$")]
    claim_type: ClaimType
    incident_date: date
    incident_location: _text(3, 200)
    description: _text(10, 2000)
    claimed_amount: Amount
    fir_number: _text(3, 50) | None = None
    incident_time: time | None = None
    witness_count: int | None = Field(default=None, ge=0, le=50)


class TransitionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    to_status: ClaimStatus
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None
    approved_amount: Decimal | None = Field(default=None, decimal_places=2)


class FraudReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: ReviewOutcome
    notes: _text(3, 1000)


# --- event payloads consumed ---------------------------------------------------------


class FraudAssessedData(BaseModel):
    claim_id: str
    risk_score: float = Field(ge=0, le=1)
    risk_level: str
    requires_review: bool
    category: str | None = None
    severity: str | None = None
    source: str | None = None


class DocumentValidatedData(BaseModel):
    document_id: str
    claim_id: str
    document_type: str
    is_valid: bool
    issues: list[str] = []


# --- responses -----------------------------------------------------------------------


class FraudOut(BaseModel):
    review_status: FraudReviewStatus
    assessed: bool
    risk_score: float | None
    risk_level: str | None
    source: str | None


class ClassificationOut(BaseModel):
    category: str
    severity: str | None


class DocumentOut(BaseModel):
    document_id: str
    document_type: str
    is_valid: bool
    issues: list[str]


class ClaimResponse(BaseModel):
    id: str
    claim_number: str
    customer_id: str
    policy_id: str
    policy_number: str
    vehicle_registration_number: str
    claim_type: ClaimType
    incident_date: date
    incident_time: time | None
    witness_count: int | None
    incident_location: str
    description: str
    claimed_amount: MoneyOut
    approved_amount: MoneyOut | None
    fir_number: str | None
    status: ClaimStatus
    fraud: FraudOut | None
    classification: ClassificationOut | None
    documents: list[DocumentOut]
    decision_reason: str | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, c: Claim, staff_view: bool) -> "ClaimResponse":
        """`staff_view=False` hides fraud data from customers (BR-CLM-18)."""
        return cls(
            id=c.id,
            claim_number=c.claim_number,
            customer_id=c.customer_id,
            policy_id=c.policy_id,
            policy_number=c.policy_number,
            vehicle_registration_number=c.vehicle_registration_number,
            claim_type=ClaimType(c.claim_type),
            incident_date=c.incident_date,
            incident_time=c.incident_time,
            witness_count=c.witness_count,
            incident_location=c.incident_location,
            description=c.description,
            claimed_amount=c.claimed_amount,
            approved_amount=c.approved_amount,
            fir_number=c.fir_number,
            status=ClaimStatus(c.status),
            fraud=None
            if not staff_view
            else FraudOut(
                review_status=FraudReviewStatus(c.fraud_review_status),
                assessed=c.fraud_assessed_at is not None,
                risk_score=c.fraud_risk_score,
                risk_level=c.fraud_risk_level,
                source=c.fraud_source,
            ),
            classification=(
                ClassificationOut(category=c.category, severity=c.severity)
                if c.category and staff_view
                else None
            ),
            documents=[
                DocumentOut(
                    document_id=d.document_id,
                    document_type=d.document_type,
                    is_valid=d.is_valid,
                    issues=d.issues,
                )
                for d in c.documents
            ],
            decision_reason=c.decision_reason,
            created_at=c.created_at,
            updated_at=c.updated_at,
        )


class ClaimList(BaseModel):
    items: list[ClaimResponse]


class HistoryEntry(BaseModel):
    from_status: ClaimStatus | None
    to_status: ClaimStatus
    actor_id: str
    actor_role: str
    reason: str | None
    created_at: datetime

    @classmethod
    def of(cls, h: StatusHistory) -> "HistoryEntry":
        return cls(
            from_status=ClaimStatus(h.from_status) if h.from_status else None,
            to_status=ClaimStatus(h.to_status),
            actor_id=h.actor_id,
            actor_role=h.actor_role,
            reason=h.reason,
            created_at=h.created_at,
        )


class HistoryList(BaseModel):
    items: list[HistoryEntry]
