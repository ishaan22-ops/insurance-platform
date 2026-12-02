"""Request/response contract. Mirrors specs/api-spec.md."""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.models import Assessment


class AssessRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: Annotated[str, StringConstraints(min_length=1, max_length=36)]


class IndicatorOut(BaseModel):
    code: str
    evidence_field: str
    detail: str


class ClassificationOut(BaseModel):
    category: str
    severity: str
    confidence: float


class RetrievalOut(BaseModel):
    """BR-FRS-16: metadata only; candidate text and ids are never returned."""

    status: str
    vectorizer_version: str | None
    candidate_count: int


class AssessmentResponse(BaseModel):
    claim_id: str
    version: int
    risk_score: float
    risk_level: str
    requires_review: bool
    indicators: list[IndicatorOut]
    classification: ClassificationOut
    explanation: str
    source: str
    classification_source: str
    model: str | None
    prompt_versions: dict
    input_tokens: int
    output_tokens: int
    cost_usd: float
    latency_ms: float
    trigger: str
    created_at: datetime
    retrieval: RetrievalOut | None = None  # None for assessments made before retrieval existed

    @classmethod
    def of(cls, a: Assessment) -> "AssessmentResponse":
        return cls(
            claim_id=a.claim_id,
            version=a.version,
            risk_score=a.risk_score,
            risk_level=a.risk_level,
            requires_review=a.requires_review,
            indicators=[IndicatorOut(**i) for i in a.indicators],
            classification=ClassificationOut(
                category=a.category, severity=a.severity, confidence=a.classification_confidence
            ),
            explanation=a.explanation,
            source=a.source,
            classification_source=a.classification_source,
            model=a.model,
            prompt_versions=a.prompt_versions,
            input_tokens=a.input_tokens,
            output_tokens=a.output_tokens,
            cost_usd=a.cost_usd,
            latency_ms=a.latency_ms,
            trigger=a.trigger,
            created_at=a.created_at,
            retrieval=RetrievalOut(
                status=a.retrieval.status,
                vectorizer_version=a.retrieval.vectorizer_version,
                candidate_count=a.retrieval.candidate_count,
            )
            if a.retrieval
            else None,
        )


class AssessmentHistory(BaseModel):
    latest: AssessmentResponse
    history: list[AssessmentResponse]
