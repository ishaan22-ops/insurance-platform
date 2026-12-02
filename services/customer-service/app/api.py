"""HTTP layer only: parse, authorise, delegate to CustomerService (specs/api-spec.md)."""

from datetime import timedelta

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.repository import SqlCustomerRepository
from app.schemas import (
    CustomerRegistration,
    CustomerResponse,
    CustomerUpdate,
    LoginRequest,
    TokenResponse,
)
from app.service import CustomerService, SecurityPolicy
from insurance_common.auth import Principal, get_principal
from insurance_common.db import get_session

router = APIRouter(prefix="/api/v1")


def get_service(request: Request, session: Session = Depends(get_session)) -> CustomerService:
    state = request.app.state
    settings = state.settings
    return CustomerService(
        repo=SqlCustomerRepository(session),
        publisher=state.publisher,
        jwt_settings=state.jwt_settings,
        policy=SecurityPolicy(
            hash_iterations=settings.password_hash_iterations,
            max_failed_logins=settings.max_failed_logins,
            lockout=timedelta(minutes=settings.lockout_minutes),
        ),
        clock=state.clock,
    )


@router.post(
    "/customers/register",
    response_model=CustomerResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["customers"],
)
def register(
    body: CustomerRegistration,
    response: Response,
    service: CustomerService = Depends(get_service),
) -> CustomerResponse:
    customer = service.register(body)
    response.headers["Location"] = f"/api/v1/customers/{customer.id}"
    return CustomerResponse.from_model(customer)


@router.post("/auth/login", response_model=TokenResponse, tags=["auth"])
def login(body: LoginRequest, service: CustomerService = Depends(get_service)) -> TokenResponse:
    result = service.authenticate(body.email, body.password)
    return TokenResponse(
        access_token=result.access_token, expires_in=result.expires_in, role=result.role
    )


@router.get("/customers/me", response_model=CustomerResponse, tags=["customers"])
def get_me(
    principal: Principal = Depends(get_principal),
    service: CustomerService = Depends(get_service),
) -> CustomerResponse:
    return CustomerResponse.from_model(service.get_customer(principal, principal.subject))


@router.patch("/customers/me", response_model=CustomerResponse, tags=["customers"])
def update_me(
    body: CustomerUpdate,
    principal: Principal = Depends(get_principal),
    service: CustomerService = Depends(get_service),
) -> CustomerResponse:
    return CustomerResponse.from_model(service.update_me(principal, body))


@router.get("/customers/{customer_id}", response_model=CustomerResponse, tags=["customers"])
def get_customer(
    customer_id: str,
    principal: Principal = Depends(get_principal),
    service: CustomerService = Depends(get_service),
) -> CustomerResponse:
    return CustomerResponse.from_model(service.get_customer(principal, customer_id))
