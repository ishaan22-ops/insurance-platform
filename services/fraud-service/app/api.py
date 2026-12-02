"""HTTP layer only (specs/api-spec.md)."""

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.agents.claim_classification import ClaimClassificationAgent
from app.agents.fraud_detection import FraudDetectionAgent
from app.narratives.retriever import NarrativeRetriever
from app.repository import SqlFraudRepository
from app.schemas import AssessmentHistory, AssessmentResponse, AssessRequest
from app.service import FraudService
from insurance_common.auth import Principal, Role, require_roles
from insurance_common.db import get_session

router = APIRouter(prefix="/api/v1/fraud", tags=["fraud"])

assessors = require_roles(Role.ADJUSTER, Role.ADMIN, Role.SYSTEM)  # BR-FRS-09
readers = require_roles(Role.ADJUSTER, Role.ADMIN)  # BR-FRS-10


def build_service(state, session: Session) -> FraudService:
    settings = state.settings
    repo = SqlFraudRepository(session)
    index = getattr(state, "narrative_index", None)  # set only when RAG_ENABLED=true
    return FraudService(
        repo=repo,
        publisher=state.publisher,
        clock=state.clock,
        classifier=ClaimClassificationAgent(state.llm, settings),
        detector=FraudDetectionAgent(
            state.llm,
            settings,
            amount_threshold=settings.fraud_review_amount_threshold,
            score_threshold=settings.fraud_review_score_threshold,
            reuse_min_similarity=settings.narrative_reuse_min_similarity,
        ),
        retriever=NarrativeRetriever(
            index,
            repo.customers_of,
            top_k=settings.narrative_retrieval_top_k,
            min_similarity=settings.narrative_reuse_min_similarity,
        )
        if index is not None
        else None,
    )


def get_service(request: Request, session: Session = Depends(get_session)) -> FraudService:
    return build_service(request.app.state, session)


@router.post("/assess", response_model=AssessmentResponse)
def assess(
    body: AssessRequest,
    _: Principal = Depends(assessors),
    service: FraudService = Depends(get_service),
) -> AssessmentResponse:
    return AssessmentResponse.of(service.reassess(body.claim_id))


@router.get("/assessments/{claim_id}", response_model=AssessmentHistory)
def assessments(
    claim_id: str,
    _: Principal = Depends(readers),
    service: FraudService = Depends(get_service),
) -> AssessmentHistory:
    items = [AssessmentResponse.of(a) for a in service.history(claim_id)]
    return AssessmentHistory(latest=items[-1], history=items)
