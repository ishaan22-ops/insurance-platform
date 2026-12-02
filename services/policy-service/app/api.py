"""HTTP layer only: parse, authorise, delegate to PolicyService (specs/api-spec.md)."""

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.domain import PolicyStatus
from app.repository import SqlPolicyRepository
from app.schemas import (
    CancelRequest,
    PolicyList,
    PolicyResponse,
    PremiumOut,
    QuoteRequest,
    QuoteResponse,
)
from app.service import PolicyService
from insurance_common.auth import Principal, Role, get_principal, require_roles
from insurance_common.db import get_session

router = APIRouter(prefix="/api/v1/policies", tags=["policies"])

customer_only = require_roles(Role.CUSTOMER)  # BR-POL-11


def get_service(request: Request, session: Session = Depends(get_session)) -> PolicyService:
    state = request.app.state
    return PolicyService(SqlPolicyRepository(session), state.publisher, state.clock)


def _out(service: PolicyService, policy) -> PolicyResponse:
    return PolicyResponse.of(policy, service.status_of(policy))


@router.post("/quote", response_model=QuoteResponse)
def quote(
    body: QuoteRequest,
    _: Principal = Depends(customer_only),
    service: PolicyService = Depends(get_service),
) -> QuoteResponse:
    q = service.quote(body)
    return QuoteResponse(
        coverage_type=q.coverage_type,
        start_date=q.start_date,
        end_date=q.end_date,
        vehicle_age=q.vehicle_age,
        premium=PremiumOut.of(q.premium),
    )


@router.post("", response_model=PolicyResponse, status_code=status.HTTP_201_CREATED)
def purchase(
    body: QuoteRequest,
    response: Response,
    principal: Principal = Depends(customer_only),
    service: PolicyService = Depends(get_service),
) -> PolicyResponse:
    policy = service.purchase(principal, body)
    response.headers["Location"] = f"/api/v1/policies/{policy.id}"
    return _out(service, policy)


@router.get("", response_model=PolicyList)
def list_policies(
    status: PolicyStatus | None = None,
    customer_id: str | None = None,
    principal: Principal = Depends(get_principal),
    service: PolicyService = Depends(get_service),
) -> PolicyList:
    policies = service.list(principal, status, customer_id)
    return PolicyList(items=[_out(service, p) for p in policies])


@router.get("/{policy_id}", response_model=PolicyResponse)
def get_policy(
    policy_id: str,
    principal: Principal = Depends(get_principal),
    service: PolicyService = Depends(get_service),
) -> PolicyResponse:
    return _out(service, service.get(principal, policy_id))


@router.post("/{policy_id}/cancel", response_model=PolicyResponse)
def cancel(
    policy_id: str,
    body: CancelRequest,
    principal: Principal = Depends(get_principal),
    service: PolicyService = Depends(get_service),
) -> PolicyResponse:
    return _out(service, service.cancel(principal, policy_id, body.reason))


@router.post("/{policy_id}/renew", response_model=PolicyResponse)
def renew(
    policy_id: str,
    principal: Principal = Depends(customer_only),
    service: PolicyService = Depends(get_service),
) -> PolicyResponse:
    return _out(service, service.renew(principal, policy_id))
