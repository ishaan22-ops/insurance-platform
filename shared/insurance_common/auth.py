"""JWT issuing/verification and FastAPI auth dependencies (SEC-01, SEC-02)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from insurance_common.errors import AuthenticationError, ForbiddenError

# Dev-only placeholder; services refuse to start with it in prod (SEC-07).
DEFAULT_DEV_SECRET = "dev-secret-change-me"  # noqa: S105  # nosec B105


class Role(StrEnum):
    CUSTOMER = "CUSTOMER"
    ADJUSTER = "ADJUSTER"
    ADMIN = "ADMIN"
    SYSTEM = "SYSTEM"


@dataclass(frozen=True)
class JWTSettings:
    secret: str
    issuer: str = "insurance-platform"
    audience: str = "insurance-api"
    algorithm: str = "HS256"
    expire_minutes: int = 30


@dataclass(frozen=True)
class Principal:
    subject: str
    role: Role

    def is_staff(self) -> bool:
        return self.role in (Role.ADJUSTER, Role.ADMIN, Role.SYSTEM)


def create_access_token(
    subject: str, role: Role, settings: JWTSettings, now: datetime | None = None
) -> tuple[str, int]:
    """Returns (token, expires_in_seconds)."""
    issued = now or datetime.now(UTC)
    expires_in = settings.expire_minutes * 60
    claims = {
        "sub": subject,
        "role": role.value,
        "iss": settings.issuer,
        "aud": settings.audience,
        "iat": issued,
        "exp": issued + timedelta(seconds=expires_in),
    }
    return jwt.encode(claims, settings.secret, algorithm=settings.algorithm), expires_in


def decode_access_token(token: str, settings: JWTSettings) -> Principal:
    try:
        claims = jwt.decode(
            token,
            settings.secret,
            algorithms=[settings.algorithm],
            audience=settings.audience,
            issuer=settings.issuer,
            options={"require": ["sub", "role", "exp", "iss", "aud"]},
        )
        return Principal(subject=str(claims["sub"]), role=Role(claims["role"]))
    except (jwt.PyJWTError, ValueError) as exc:
        raise AuthenticationError("Invalid or expired token", code="INVALID_TOKEN") from exc


_bearer = HTTPBearer(auto_error=False)


def get_principal(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> Principal:
    """Requires `app.state.jwt_settings` to be set by the service's create_app()."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AuthenticationError("Authentication required")
    return decode_access_token(credentials.credentials, request.app.state.jwt_settings)


def require_roles(*roles: Role) -> Callable[[Principal], Principal]:
    allowed = set(roles)

    def dependency(principal: Principal = Depends(get_principal)) -> Principal:
        if principal.role not in allowed:
            raise ForbiddenError("Insufficient permissions")
        return principal

    return dependency
