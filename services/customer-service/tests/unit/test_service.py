from datetime import timedelta

import jwt
import pytest

from app.models import Customer
from app.schemas import CustomerRegistration, CustomerUpdate
from app.service import CustomerService, SecurityPolicy
from insurance_common.auth import JWTSettings, Principal, Role
from insurance_common.errors import AuthenticationError, BusinessRuleViolation, ConflictError
from insurance_common.events import InMemoryPublisher
from tests.support import TEST_ITERATIONS, FakeClock, registration_payload

pytestmark = pytest.mark.unit

JWT = JWTSettings(secret="unit-test-secret-of-at-least-32-bytes")


class FakeRepository:
    def __init__(self) -> None:
        self.rows: dict[str, Customer] = {}
        self.saves = 0

    def get(self, customer_id: str) -> Customer | None:
        return self.rows.get(customer_id)

    def get_by_email(self, email: str) -> Customer | None:
        return next((c for c in self.rows.values() if c.email == email), None)

    def add(self, customer: Customer) -> Customer:
        self.rows[customer.id] = customer
        return customer

    def save(self, customer: Customer) -> Customer:
        self.saves += 1
        return customer


class FailingPublisher:
    def publish(self, event) -> None:
        raise ConnectionError("broker down")


@pytest.fixture
def repo() -> FakeRepository:
    return FakeRepository()


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def publisher() -> InMemoryPublisher:
    return InMemoryPublisher()


@pytest.fixture
def service(repo, publisher, clock) -> CustomerService:
    return CustomerService(repo, publisher, JWT, SecurityPolicy(TEST_ITERATIONS), clock)


def register(service: CustomerService, **overrides) -> Customer:
    return service.register(CustomerRegistration(**registration_payload(**overrides)))


def test_cs_tc_02_registration_publishes_event_without_pii(service, publisher):
    customer = register(service)
    [event] = publisher.of_type("customer.registered")
    assert event.data == {"customer_id": customer.id, "full_name": "Asha Rao"}
    assert event.producer == "customer-service"


def test_registration_normalises_and_defaults(service):
    customer = register(service, email="  Asha.Rao@Example.COM ")
    assert customer.email == "asha.rao@example.com"
    assert customer.role == "CUSTOMER"
    assert customer.phone == "+919876543210"
    assert customer.driving_licence_number == "MH1220150012345"
    assert customer.password_hash.startswith("pbkdf2_sha256$")


def test_cs_tc_03_duplicate_email_case_insensitive(service, publisher):
    register(service)
    with pytest.raises(ConflictError) as exc:
        register(service, email="ASHA.RAO@example.com")
    assert exc.value.code == "EMAIL_ALREADY_REGISTERED"
    assert len(publisher.of_type("customer.registered")) == 1


def test_cs_tc_05_underage_rejected_by_service(service, repo):
    with pytest.raises(BusinessRuleViolation) as exc:
        register(service, date_of_birth="2008-12-02")
    assert exc.value.code == "AGE_REQUIREMENT_NOT_MET"
    assert repo.rows == {}


def test_cs_tc_07_weak_password_rejected_by_service(service):
    with pytest.raises(BusinessRuleViolation) as exc:
        register(service, password="weak")
    assert exc.value.code == "WEAK_PASSWORD"


def test_cs_tc_12_login_issues_valid_jwt(service, clock):
    customer = register(service)
    result = service.authenticate("asha.rao@example.com", "Secret123")
    claims = jwt.decode(
        result.access_token,
        JWT.secret,
        algorithms=["HS256"],
        audience=JWT.audience,
        options={"verify_exp": False, "verify_iat": False},  # fixed clock is not wall time
    )
    assert claims["sub"] == customer.id
    assert claims["role"] == "CUSTOMER"
    assert claims["iss"] == "insurance-platform"
    assert claims["exp"] - claims["iat"] == 30 * 60
    assert result.expires_in == 1800


def test_cs_tc_14_five_failures_lock_account(service, repo):
    customer = register(service)
    for _ in range(5):
        with pytest.raises(AuthenticationError):
            service.authenticate(customer.email, "WrongPass1")
    assert customer.locked_until is not None
    with pytest.raises(AuthenticationError) as exc:
        service.authenticate(customer.email, "Secret123")
    assert exc.value.code == "INVALID_CREDENTIALS"


def test_cs_tc_14_four_failures_do_not_lock(service):
    customer = register(service)
    for _ in range(4):
        with pytest.raises(AuthenticationError):
            service.authenticate(customer.email, "WrongPass1")
    assert customer.locked_until is None
    service.authenticate(customer.email, "Secret123")


def test_cs_tc_15_lock_expires_after_15_minutes(service, clock):
    customer = register(service)
    for _ in range(5):
        with pytest.raises(AuthenticationError):
            service.authenticate(customer.email, "WrongPass1")
    clock.advance(minutes=14, seconds=59)
    with pytest.raises(AuthenticationError):
        service.authenticate(customer.email, "Secret123")
    clock.advance(seconds=1)
    service.authenticate(customer.email, "Secret123")
    assert customer.failed_login_attempts == 0
    assert customer.locked_until is None


def test_cs_tc_16_success_resets_failed_counter(service):
    customer = register(service)
    for _ in range(3):
        with pytest.raises(AuthenticationError):
            service.authenticate(customer.email, "WrongPass1")
    service.authenticate(customer.email, "Secret123")
    assert customer.failed_login_attempts == 0


def test_cs_tc_28_deactivated_account_cannot_log_in(service):
    customer = register(service)
    customer.is_active = False
    with pytest.raises(AuthenticationError) as exc:
        service.authenticate(customer.email, "Secret123")
    assert exc.value.code == "INVALID_CREDENTIALS"


def test_unknown_email_gives_invalid_credentials(service):
    with pytest.raises(AuthenticationError) as exc:
        service.authenticate("nobody@example.com", "Secret123")
    assert exc.value.code == "INVALID_CREDENTIALS"


def test_cs_tc_19_update_changes_fields_and_publishes_names(service, publisher, clock):
    customer = register(service)
    principal = Principal(customer.id, Role.CUSTOMER)
    clock.advance(hours=1)
    update = CustomerUpdate(
        phone="+91 91234 56789",
        address={
            "line1": "1 New St",
            "city": "Mumbai",
            "state": "Maharashtra",
            "pincode": "400001",
        },
    )
    updated = service.update_me(principal, update)
    assert updated.phone == "+919123456789"
    assert updated.city == "Mumbai"
    assert updated.updated_at == clock.now
    [event] = publisher.of_type("customer.updated")
    assert event.data == {"customer_id": customer.id, "changed_fields": ["address", "phone"]}


def test_cs_tc_21_unchanged_values_rejected(service):
    customer = register(service)
    principal = Principal(customer.id, Role.CUSTOMER)
    with pytest.raises(BusinessRuleViolation) as exc:
        service.update_me(principal, CustomerUpdate(full_name="Asha Rao", phone="9876543210"))
    assert exc.value.code == "NO_FIELDS_TO_UPDATE"
    with pytest.raises(BusinessRuleViolation):
        service.update_me(principal, CustomerUpdate())


def test_licence_can_be_removed_with_null(service):
    customer = register(service)
    principal = Principal(customer.id, Role.CUSTOMER)
    service.update_me(principal, CustomerUpdate(driving_licence_number=None))
    assert customer.driving_licence_number is None


def test_cs_tc_26_publish_failure_does_not_fail_registration(repo, clock, caplog):
    service = CustomerService(repo, FailingPublisher(), JWT, SecurityPolicy(TEST_ITERATIONS), clock)
    customer = register(service)
    assert repo.get(customer.id) is customer
    assert any(r.message == "event publish failed" and r.exc_info for r in caplog.records)


def test_cs_tc_29_create_staff_account(service):
    staff = service.create_staff("Adj@Insurer.in", "Ada Adjuster", Role.ADJUSTER, "Adjuster123")
    assert staff.role == "ADJUSTER"
    assert staff.email == "adj@insurer.in"
    assert staff.phone is None
    assert service.authenticate("adj@insurer.in", "Adjuster123").role == "ADJUSTER"


def test_create_staff_rejects_customer_role(service):
    with pytest.raises(BusinessRuleViolation):
        service.create_staff("x@insurer.in", "X", Role.CUSTOMER, "Adjuster123")


def test_lockout_window_configurable(repo, publisher, clock):
    policy = SecurityPolicy(TEST_ITERATIONS, max_failed_logins=2, lockout=timedelta(minutes=1))
    service = CustomerService(repo, publisher, JWT, policy, clock)
    customer = register(service)
    for _ in range(2):
        with pytest.raises(AuthenticationError):
            service.authenticate(customer.email, "WrongPass1")
    assert customer.locked_until == clock.now + timedelta(minutes=1)
