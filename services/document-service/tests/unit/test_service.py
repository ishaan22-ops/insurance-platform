from datetime import UTC, datetime

import pytest

from app.agents.document_validation import DocumentValidationAgent
from app.clients import ClaimServiceUnavailable
from app.files import LocalStorage
from app.models import Document
from app.service import DocumentService
from insurance_common.auth import Principal, Role
from insurance_common.errors import NotFoundError
from insurance_common.events import InMemoryPublisher
from tests.support import FIR_TEXT, FakeClaimClient, FakeCustomerClient, claim, make_pdf

pytestmark = pytest.mark.unit

ALICE = Principal("cust-1", Role.CUSTOMER)


class FakeRepository:
    def __init__(self) -> None:
        self.rows: dict[str, Document] = {}

    def get(self, document_id):
        return self.rows.get(document_id)

    def for_claim(self, claim_id):
        return [d for d in self.rows.values() if d.claim_id == claim_id]

    def count_for_claim(self, claim_id):
        return len(self.for_claim(claim_id))

    def exists_on_claim(self, claim_id, sha256):
        return any(d.sha256 == sha256 for d in self.for_claim(claim_id))

    def count_elsewhere(self, sha256, claim_id):
        return len(
            {
                d.claim_id
                for d in self.rows.values()
                if d.sha256 == sha256 and d.claim_id != claim_id
            }
        )

    def add(self, document):
        self.rows[document.id] = document
        return document

    def commit(self):
        pass


class CrashingAgent(DocumentValidationAgent):
    def validate(self, inp):
        raise RuntimeError("model exploded")


@pytest.fixture
def parts(tmp_path):
    return {
        "repo": FakeRepository(),
        "storage": LocalStorage(tmp_path),
        "publisher": InMemoryPublisher(),
        "claims": FakeClaimClient(claim()),
    }


def make_service(parts, agent=None, customers=None) -> DocumentService:
    return DocumentService(
        parts["repo"],
        parts["storage"],
        parts["publisher"],
        lambda: datetime.now(UTC),
        agent or DocumentValidationAgent(),
        parts["claims"],
        customers or FakeCustomerClient(),
    )


def upload(service, data=None):
    data = data or make_pdf(FIR_TEXT.format(date="20/11/2026"))
    return service.upload(ALICE, "clm-1", "FIR", "fir.pdf", data, "tok")


def test_ds_tc_02_claim_service_down_stores_nothing(parts, tmp_path):
    parts["claims"].unavailable = True
    with pytest.raises(ClaimServiceUnavailable):
        upload(make_service(parts))
    assert parts["repo"].rows == {}
    assert list(tmp_path.iterdir()) == []


def test_ds_tc_02_foreign_claim_not_found(parts):
    parts["claims"] = FakeClaimClient(claim(customer_id="someone-else"))
    with pytest.raises(NotFoundError) as exc:
        upload(make_service(parts))
    assert exc.value.code == "CLAIM_NOT_FOUND"


def test_validation_publishes_result(parts):
    service = make_service(parts)
    document = upload(service)
    validated = service.validate(document.id)
    assert validated.validation_status == "VALID"
    [event] = parts["publisher"].of_type("document.validated")
    assert event.data | {"document_id": None} == {
        "document_id": None,
        "claim_id": "clm-1",
        "document_type": "FIR",
        "is_valid": True,
        "issues": [],
        "detected_type": "FIR",
        "duplicate_count": 0,
        "source": "rules",
    }


def test_ds_tc_16_validator_crash_marks_error_without_event(parts):
    service = make_service(parts, agent=CrashingAgent())
    document = upload(service)
    assert service.validate(document.id).validation_status == "ERROR"
    assert parts["publisher"].of_type("document.validated") == []


def test_ds_tc_18_customer_name_unavailable_skips_name_check(parts):
    service = make_service(parts, customers=FakeCustomerClient(name=None))
    text = "Certificate of Registration Regn. No. MH12AB1234 Owner Name: SOMEONE ELSE."
    document = service.upload(ALICE, "clm-1", "RC_COPY", "rc.pdf", make_pdf(text), "tok")
    assert document.customer_name is None
    assert service.validate(document.id).validation_status == "VALID"


def test_upload_without_claim_client_fails_loudly(parts):
    parts["claims"] = None
    with pytest.raises(RuntimeError, match="claim client"):
        upload(make_service(parts))


def test_validate_unknown_document(parts):
    with pytest.raises(NotFoundError):
        make_service(parts).validate("nope")
