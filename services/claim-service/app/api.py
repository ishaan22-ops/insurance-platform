"""HTTP layer only: parse, authorise, delegate to ClaimService (specs/api-spec.md)."""

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.domain import ClaimStatus
from app.repository import SqlClaimRepository
from app.schemas import (
    ClaimList,
    ClaimResponse,
    ClaimSubmission,
    FraudReviewRequest,
    HistoryEntry,
    HistoryList,
    TransitionRequest,
)
from app.service import ClaimService, FraudThresholds
from insurance_common.auth import Principal, Role, get_principal, require_roles
from insurance_common.db import get_session

router = APIRouter(prefix="/api/v1/claims", tags=["claims"])

customer_only = require_roles(Role.CUSTOMER)  # BR-CLM-15
adjusters = require_roles(Role.ADJUSTER, Role.ADMIN)  # BR-CLM-12
_bearer = HTTPBearer(auto_error=False)


def build_service(state, session: Session) -> ClaimService:
    settings = state.settings
    return ClaimService(
        repo=SqlClaimRepository(session),
        publisher=state.publisher,
        clock=state.clock,
        thresholds=FraudThresholds(
            amount=settings.fraud_review_amount_threshold,
            score=settings.fraud_review_score_threshold,
        ),
        policy_client=state.policy_client,
    )


def get_service(request: Request, session: Session = Depends(get_session)) -> ClaimService:
    return build_service(request.app.state, session)


def raw_token(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> str:
    # Only reached after get_principal has validated the same header.
    return credentials.credentials if credentials else ""


@router.post("", response_model=ClaimResponse, status_code=status.HTTP_201_CREATED)
def submit(
    body: ClaimSubmission,
    response: Response,
    principal: Principal = Depends(customer_only),
    token: str = Depends(raw_token),
    service: ClaimService = Depends(get_service),
) -> ClaimResponse:
    claim = service.submit(principal, body, token)
    response.headers["Location"] = f"/api/v1/claims/{claim.id}"
    return ClaimResponse.of(claim, staff_view=False)


@router.get("", response_model=ClaimList)
def list_claims(
    status: ClaimStatus | None = None,
    principal: Principal = Depends(get_principal),
    service: ClaimService = Depends(get_service),
) -> ClaimList:
    return ClaimList(
        items=[ClaimResponse.of(c, principal.is_staff()) for c in service.list(principal, status)]
    )


@router.get("/{claim_id}", response_model=ClaimResponse)
def get_claim(
    claim_id: str,
    principal: Principal = Depends(get_principal),
    service: ClaimService = Depends(get_service),
) -> ClaimResponse:
    return ClaimResponse.of(service.get(principal, claim_id), principal.is_staff())


@router.get("/{claim_id}/history", response_model=HistoryList)
def get_history(
    claim_id: str,
    principal: Principal = Depends(get_principal),
    service: ClaimService = Depends(get_service),
) -> HistoryList:
    claim = service.get(principal, claim_id)
    return HistoryList(items=[HistoryEntry.of(h) for h in claim.history])


@router.post("/{claim_id}/transition", response_model=ClaimResponse)
def transition(
    claim_id: str,
    body: TransitionRequest,
    principal: Principal = Depends(adjusters),
    service: ClaimService = Depends(get_service),
) -> ClaimResponse:
    claim = service.transition(
        principal, claim_id, body.to_status, body.reason, body.approved_amount
    )
    return ClaimResponse.of(claim, staff_view=True)


@router.post("/{claim_id}/fraud-review", response_model=ClaimResponse)
def fraud_review(
    claim_id: str,
    body: FraudReviewRequest,
    principal: Principal = Depends(adjusters),
    service: ClaimService = Depends(get_service),
) -> ClaimResponse:
    claim = service.fraud_review(principal, claim_id, body.outcome, body.notes)
    return ClaimResponse.of(claim, staff_view=True)
