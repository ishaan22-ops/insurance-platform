"""Use cases and business rules (specs/business-rules.md). No FastAPI or SQL here."""

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache

from app import domain
from app.models import Customer
from app.passwords import hash_password, verify_password
from app.repository import CustomerRepository
from app.schemas import CustomerRegistration, CustomerUpdate
from insurance_common.auth import JWTSettings, Principal, Role, create_access_token
from insurance_common.errors import BusinessRuleViolation, NotFoundError
from insurance_common.events import Event, EventPublisher, publish_safely

logger = logging.getLogger(__name__)

SERVICE_NAME = "customer-service"
STAFF_ROLES = (Role.ADJUSTER, Role.ADMIN)


@dataclass(frozen=True)
class AuthResult:
    access_token: str
    expires_in: int
    role: str


@dataclass(frozen=True)
class SecurityPolicy:
    hash_iterations: int
    max_failed_logins: int = 5
    lockout: timedelta = timedelta(minutes=15)


@lru_cache
def _dummy_hash(iterations: int) -> str:
    return hash_password("timing-equaliser", iterations)


class CustomerNotFound(NotFoundError):
    def __init__(self) -> None:
        super().__init__("Customer not found", "CUSTOMER_NOT_FOUND")


class CustomerService:
    def __init__(
        self,
        repo: CustomerRepository,
        publisher: EventPublisher,
        jwt_settings: JWTSettings,
        policy: SecurityPolicy,
        clock: Callable[[], datetime],
    ) -> None:
        self.repo = repo
        self.publisher = publisher
        self.jwt_settings = jwt_settings
        self.policy = policy
        self.clock = clock

    # --- registration -------------------------------------------------------------------

    def register(self, data: CustomerRegistration) -> Customer:
        now = self.clock()
        email = domain.normalise_email(data.email)  # BR-CUS-01
        domain.check_password_strength(data.password)  # BR-CUS-03
        domain.check_age(data.date_of_birth, now.date())  # BR-CUS-02
        if self.repo.get_by_email(email) is not None:
            raise domain.EmailAlreadyRegistered()

        customer = Customer(
            id=str(uuid.uuid4()),
            email=email,
            password_hash=hash_password(data.password, self.policy.hash_iterations),
            full_name=data.full_name,
            phone=data.phone,
            date_of_birth=data.date_of_birth,
            address_line1=data.address.line1,
            address_line2=data.address.line2,
            city=data.address.city,
            state=data.address.state,
            pincode=data.address.pincode,
            driving_licence_number=data.driving_licence_number,
            role=Role.CUSTOMER.value,  # BR-CUS-05
            is_active=True,
            failed_login_attempts=0,
            locked_until=None,
            created_at=now,
            updated_at=now,
        )
        self.repo.add(customer)
        logger.info(
            "customer registered",
            extra={"event": "customer.registered", "customer_id": customer.id},
        )
        self._publish(
            "customer.registered", {"customer_id": customer.id, "full_name": customer.full_name}
        )
        return customer

    def create_staff(self, email: str, full_name: str, role: Role, password: str) -> Customer:
        """Operator-only path for ADJUSTER/ADMIN accounts (BR-CUS-05)."""
        if role not in STAFF_ROLES:
            raise BusinessRuleViolation("Role must be ADJUSTER or ADMIN", "INVALID_STAFF_ROLE")
        domain.check_password_strength(password)
        email = domain.normalise_email(email)
        if self.repo.get_by_email(email) is not None:
            raise domain.EmailAlreadyRegistered()
        now = self.clock()
        staff = Customer(
            id=str(uuid.uuid4()),
            email=email,
            password_hash=hash_password(password, self.policy.hash_iterations),
            full_name=full_name,
            role=role.value,
            is_active=True,
            failed_login_attempts=0,
            created_at=now,
            updated_at=now,
        )
        self.repo.add(staff)
        logger.info("staff account created", extra={"customer_id": staff.id, "role": role.value})
        return staff

    # --- authentication -----------------------------------------------------------------

    def authenticate(self, email: str, password: str) -> AuthResult:
        now = self.clock()
        account = self.repo.get_by_email(domain.normalise_email(email))
        if account is None:
            # Equal hashing cost so response time does not reveal the email (BR-CUS-06).
            verify_password(password, _dummy_hash(self.policy.hash_iterations))
            logger.info("login failed", extra={"reason": "unknown_account"})
            raise domain.InvalidCredentials()

        # BR-CUS-07: an expired lock starts a fresh window.
        if account.locked_until is not None and account.locked_until <= now:
            account.locked_until = None
            account.failed_login_attempts = 0

        if account.locked_until is not None:
            logger.warning("login rejected: account locked", extra={"customer_id": account.id})
            raise domain.InvalidCredentials()

        if not verify_password(password, account.password_hash):
            self._record_failure(account, now)
            raise domain.InvalidCredentials()

        if not account.is_active:  # BR-CUS-06
            logger.info("login failed", extra={"customer_id": account.id, "reason": "inactive"})
            raise domain.InvalidCredentials()

        if account.failed_login_attempts:
            account.failed_login_attempts = 0
            self.repo.save(account)

        token, expires_in = create_access_token(
            account.id, Role(account.role), self.jwt_settings, now=now
        )
        logger.info("login succeeded", extra={"customer_id": account.id})
        return AuthResult(access_token=token, expires_in=expires_in, role=account.role)

    def _record_failure(self, account: Customer, now: datetime) -> None:
        account.failed_login_attempts += 1
        if account.failed_login_attempts >= self.policy.max_failed_logins:
            account.locked_until = now + self.policy.lockout
            logger.warning("account locked", extra={"customer_id": account.id})
        else:
            logger.info(
                "login failed",
                extra={"customer_id": account.id, "reason": "bad_password"},
            )
        self.repo.save(account)

    # --- profile ------------------------------------------------------------------------

    def get_customer(self, principal: Principal, customer_id: str) -> Customer:
        # BR-CUS-10: customers only see themselves; 404 (not 403) avoids id enumeration.
        if not principal.is_staff() and principal.subject != customer_id:
            raise CustomerNotFound()
        customer = self.repo.get(customer_id)
        if customer is None:
            raise CustomerNotFound()
        return customer

    def update_me(self, principal: Principal, changes: CustomerUpdate) -> Customer:
        customer = self.get_customer(principal, principal.subject)
        current = {
            "full_name": customer.full_name,
            "phone": customer.phone,
            "driving_licence_number": customer.driving_licence_number,
            "address": (
                customer.address_line1,
                customer.address_line2,
                customer.city,
                customer.state,
                customer.pincode,
            ),
        }
        changed: list[str] = []
        for name in changes.model_fields_set:
            value = getattr(changes, name)
            new = (
                (value.line1, value.line2, value.city, value.state, value.pincode)
                if name == "address"
                else value
            )
            if new != current[name]:
                changed.append(name)

        if not changed:  # BR-CUS-09
            raise BusinessRuleViolation("No fields to update", "NO_FIELDS_TO_UPDATE")

        for name in changed:
            if name == "address":
                a = changes.address
                customer.address_line1, customer.address_line2 = a.line1, a.line2
                customer.city, customer.state, customer.pincode = a.city, a.state, a.pincode
            else:
                setattr(customer, name, getattr(changes, name))
        customer.updated_at = self.clock()
        self.repo.save(customer)

        changed.sort()
        logger.info(
            "customer updated",
            extra={"event": "customer.updated", "customer_id": customer.id, "fields": changed},
        )
        # BR-CUS-14: field names only, never values.
        self._publish("customer.updated", {"customer_id": customer.id, "changed_fields": changed})
        return customer

    def _publish(self, event_type: str, data: dict) -> None:
        publish_safely(
            self.publisher, Event(event_type=event_type, producer=SERVICE_NAME, data=data)
        )
