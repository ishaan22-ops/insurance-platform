"""Request/response contract. Mirrors specs/api-spec.md."""

from datetime import date, datetime
from typing import Annotated, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    model_validator,
)

from app.domain import normalise_licence, normalise_phone
from app.models import Customer

Phone = Annotated[str, Field(max_length=20), AfterValidator(normalise_phone)]
Licence = Annotated[str, Field(max_length=25), AfterValidator(normalise_licence)]
FullName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]
Password = Annotated[str, Field(max_length=1024)]


def _text(max_length: int, min_length: int = 1):
    return Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=min_length, max_length=max_length),
    ]


class Address(BaseModel):
    model_config = ConfigDict(extra="forbid")

    line1: _text(200)
    line2: _text(200, 0) | None = None
    city: _text(100)
    state: _text(100)
    pincode: Annotated[str, StringConstraints(pattern=r"^[1-9][0-9]{5}$")]  # BR-CUS-13


class CustomerRegistration(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr = Field(max_length=254)
    password: Password
    full_name: FullName
    phone: Phone
    date_of_birth: date
    address: Address
    driving_licence_number: Licence | None = None


class CustomerUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")  # BR-CUS-08: email/date_of_birth rejected

    full_name: FullName | None = None
    phone: Phone | None = None
    address: Address | None = None
    driving_licence_number: Licence | None = None

    @model_validator(mode="after")
    def _only_licence_nullable(self) -> Self:
        for name in ("full_name", "phone", "address"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        return self


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(max_length=254)
    password: Password


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105 - OAuth2 token type, not a secret
    expires_in: int
    role: str


class CustomerResponse(BaseModel):
    id: str
    email: str
    full_name: str
    phone: str | None
    date_of_birth: date | None
    address: Address | None
    driving_licence_number: str | None
    role: str
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_model(cls, c: Customer) -> "CustomerResponse":
        address = None
        if c.address_line1 is not None:
            address = Address(
                line1=c.address_line1,
                line2=c.address_line2,
                city=c.city,
                state=c.state,
                pincode=c.pincode,
            )
        return cls(
            id=c.id,
            email=c.email,
            full_name=c.full_name,
            phone=c.phone,
            date_of_birth=c.date_of_birth,
            address=address,
            driving_licence_number=c.driving_licence_number,
            role=c.role,
            created_at=c.created_at,
            updated_at=c.updated_at,
        )
