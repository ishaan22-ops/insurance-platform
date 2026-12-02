"""FS-TC-01..07, 10, 17: FraudService over an in-memory SQLite store."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.agents.claim_classification import ClaimClassificationAgent
from app.agents.fraud_detection import FraudDetectionAgent
from app.database import Base
from app.repository import SqlFraudRepository
from app.service import FraudService
from insurance_common.errors import NotFoundError
from insurance_common.events import Event, InMemoryPublisher
from insurance_common.llm import FakeLLMClient
from tests.support import NOW, FakeClock, doc_validated, submitted

pytestmark = pytest.mark.unit


@pytest.fixture
def session():
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine, expire_on_commit=False)() as s:
        yield s
    engine.dispose()


@pytest.fixture
def publisher():
    return InMemoryPublisher()


def make_service(session, publisher, llm=None, amount_threshold=Decimal("100000")):
    return FraudService(
        SqlFraudRepository(session),
        publisher,
        FakeClock(),
        ClaimClassificationAgent(llm),
        FraudDetectionAgent(llm, amount_threshold=amount_threshold),
    )


@pytest.fixture
def service(session, publisher):
    return make_service(session, publisher)


def test_fs_tc_01_submission_assessed_and_published(service, publisher):
    service.handle_event(submitted())
    [assessment] = service.history("clm-1")
    assert (assessment.version, assessment.risk_level, assessment.category) == (
        1,
        "LOW",
        "COLLISION",
    )
    [event] = publisher.of_type("fraud.assessed")
    assert event.data == {
        "claim_id": "clm-1",
        "customer_id": "cust-1",
        "version": 1,
        "risk_score": 0.0,
        "risk_level": "LOW",
        "requires_review": False,
        "indicators": [],
        "category": "COLLISION",
        "severity": "LOW",
        "source": "rules",
        "trigger": "claim.submitted",
    }


def test_fs_tc_02_duplicate_event_ignored(service, publisher):
    event = submitted(event_id="evt-1")
    service.handle_event(event)
    service.handle_event(event)
    assert len(service.history("clm-1")) == 1
    assert len(publisher.events) == 1


def test_fs_tc_03_derived_signals(service, session):
    # submitted 1 Dec 00:30 IST (= 30 Nov 19:00 UTC); incident 25 Nov 23:40
    service.handle_event(
        submitted(
            occurred_at=datetime(2026, 11, 30, 19, 0, tzinfo=UTC),
            incident_date="2026-11-25",
            incident_time="23:40",
            policy_term_start_date="2026-11-20",
        )
    )
    snapshot = SqlFraudRepository(session).get_snapshot("clm-1")
    _, inp = service.fraud_input(snapshot)
    assert (inp.policy_age_days, inp.days_to_report, inp.incident_hour) == (5, 6, 23)
    assert inp.fir_number is None


def test_fs_tc_03_prior_claims_window(service, session):
    service.handle_event(submitted("old", occurred_at=NOW - timedelta(days=366)))
    service.handle_event(submitted("a", occurred_at=NOW - timedelta(days=300)))
    service.handle_event(submitted("b", occurred_at=NOW - timedelta(days=10)))
    service.handle_event(submitted("other-customer", customer_id="cust-9"))
    service.handle_event(submitted("now"))
    snapshot = SqlFraudRepository(session).get_snapshot("now")
    assert service.fraud_input(snapshot)[1].prior_claims_12m == 2


def test_fs_tc_04_early_night_claim_high(service):
    service.handle_event(
        submitted(policy_term_start_date="2026-11-23", incident_time="23:00", witness_count=0)
    )
    latest = service.history("clm-1")[-1]
    assert latest.risk_level == "HIGH" and latest.requires_review
    assert [i["code"] for i in latest.indicators] == ["EARLY_CLAIM", "NIGHT_INCIDENT_NO_WITNESS"]


def test_fs_tc_05_amount_threshold_forces_review(service, session, publisher):
    service.handle_event(submitted(claimed_amount="120000.00", fir_provided=True))
    latest = service.history("clm-1")[-1]
    assert (latest.risk_level, latest.requires_review) == ("LOW", True)
    lenient = make_service(session, publisher, amount_threshold=Decimal("500000"))
    assert lenient.reassess("clm-1").requires_review is False


def test_fs_tc_06_third_claim_in_year(service):
    service.handle_event(submitted("a", occurred_at=NOW - timedelta(days=100)))
    service.handle_event(submitted("b", occurred_at=NOW - timedelta(days=50)))
    service.handle_event(submitted("c"))
    assert "HIGH_CLAIM_FREQUENCY" in [i["code"] for i in service.history("c")[-1].indicators]


def test_fs_tc_07_duplicate_documents_trigger_reassessment(service, publisher):
    service.handle_event(submitted())
    service.handle_event(doc_validated(duplicate_count=1))
    history = service.history("clm-1")
    assert [a.version for a in history] == [1, 2]
    assert history[-1].trigger == "document.validated"
    assert [i["code"] for i in history[-1].indicators] == ["DUPLICATE_DOCUMENT"]
    assert history[-1].risk_level == "HIGH"
    service.handle_event(doc_validated(duplicate_count=1))  # not higher: no new version
    service.handle_event(doc_validated(duplicate_count=0))
    assert len(service.history("clm-1")) == 2
    assert len(publisher.of_type("fraud.assessed")) == 2


def test_document_event_for_unknown_claim_ignored(service, publisher):
    service.handle_event(doc_validated("ghost"))
    assert publisher.events == []


def test_fs_tc_10_assessment_records_ai_metadata(session, publisher):
    llm = FakeLLMClient(
        lambda system, content: (
            {"category": "COLLISION", "severity": "LOW", "confidence": 0.9, "rationale": "r"}
            if "category" in system
            else {"indicators": [], "explanation": "Low risk."}
        )
    )
    service = make_service(session, publisher, llm=llm)
    service.handle_event(submitted())
    latest = service.history("clm-1")[-1]
    assert (latest.source, latest.classification_source, latest.model) == (
        "llm",
        "llm",
        "fake-model",
    )
    assert latest.prompt_versions == {"classification": 1, "fraud": 2}
    assert (latest.input_tokens, latest.output_tokens) == (1000, 200)
    assert latest.cost_usd == pytest.approx((1000 * 4 + 200 * 20) / 1e6)
    assert latest.explanation == "Low risk."


def test_reassess_and_history_errors(service):
    with pytest.raises(NotFoundError) as exc:
        service.reassess("nope")
    assert exc.value.code == "CLAIM_NOT_FOUND"
    with pytest.raises(NotFoundError) as exc:
        service.history("nope")
    assert exc.value.code == "ASSESSMENT_NOT_FOUND"


def test_fs_tc_17_unknown_and_malformed_events(service, publisher):
    service.handle_event(Event(event_type="policy.purchased", producer="p", data={}))
    assert publisher.events == []
    with pytest.raises(ValueError, match="malformed"):
        service.handle_event(Event(event_type="claim.submitted", producer="p", data={"x": 1}))
