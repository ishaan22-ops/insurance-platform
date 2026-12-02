import pytest

from app.consumer import ROUTING_KEYS, make_handler
from insurance_common.auth import Role
from insurance_common.events import Outcome, process_message
from tests.support import doc_validated, submitted

pytestmark = pytest.mark.integration


def deliver(app, event) -> Outcome:
    state = app.state
    handle = make_handler(state.settings, state.publisher, state.session_factory, None)
    return process_message(handle, event.model_dump_json().encode(), attempt=1)


def test_fs_tc_01_consumer_path_assesses(app, client, headers, publisher):
    assert deliver(app, submitted(policy_term_start_date="2026-11-25")) == Outcome.ACK
    body = client.get("/api/v1/fraud/assessments/clm-1", headers=headers()).json()
    assert body["latest"]["version"] == 1
    assert body["latest"]["indicators"][0]["code"] == "EARLY_CLAIM"
    assert body["latest"]["classification"]["category"] == "COLLISION"
    assert body["latest"]["source"] == "rules"
    assert len(publisher.of_type("fraud.assessed")) == 1


def test_fs_tc_02_redelivery_over_sql(app, client, headers):
    event = submitted(event_id="evt-1")
    deliver(app, event)
    deliver(app, event)
    assert (
        len(client.get("/api/v1/fraud/assessments/clm-1", headers=headers()).json()["history"]) == 1
    )


def test_fs_tc_07_document_event_over_sql(app, client, headers):
    deliver(app, submitted())
    deliver(app, doc_validated())
    history = client.get("/api/v1/fraud/assessments/clm-1", headers=headers()).json()["history"]
    assert [h["trigger"] for h in history] == ["claim.submitted", "document.validated"]


@pytest.mark.parametrize("role", [Role.ADJUSTER, Role.ADMIN, Role.SYSTEM])
def test_fs_tc_08_manual_reassessment(app, client, headers, publisher, role):
    deliver(app, submitted())
    response = client.post(
        "/api/v1/fraud/assess", json={"claim_id": "clm-1"}, headers=headers("staff", role)
    )
    assert response.status_code == 200
    assert (response.json()["version"], response.json()["trigger"]) == (2, "manual")
    assert len(publisher.of_type("fraud.assessed")) == 2


def test_fs_tc_08_reassess_errors(client, headers):
    assert (
        client.post("/api/v1/fraud/assess", json={"claim_id": "nope"}, headers=headers()).json()[
            "error"
        ]["code"]
        == "CLAIM_NOT_FOUND"
    )
    assert (
        client.post(
            "/api/v1/fraud/assess", json={"claim_id": "x"}, headers=headers("c", Role.CUSTOMER)
        ).status_code
        == 403
    )


def test_fs_tc_09_read_access(app, client, headers):
    deliver(app, submitted())
    url = "/api/v1/fraud/assessments/clm-1"
    assert client.get(url, headers=headers("c", Role.CUSTOMER)).status_code == 403
    assert client.get(url, headers=headers("s", Role.SYSTEM)).status_code == 403
    assert client.get(url).status_code == 401
    missing = client.get("/api/v1/fraud/assessments/nope", headers=headers())
    assert missing.json()["error"]["code"] == "ASSESSMENT_NOT_FOUND"


def test_consumer_routing_and_retry(app):
    assert set(ROUTING_KEYS) == {"claim.submitted", "document.validated"}
    state = app.state
    handle = make_handler(state.settings, state.publisher, state.session_factory, None)
    bad = submitted().model_copy(update={"data": {"claim_id": "x"}}).model_dump_json().encode()
    assert process_message(handle, bad, attempt=1) == Outcome.RETRY


def test_fs_tc_18_health(client):
    assert client.get("/health").json() == {"status": "ok", "service": "fraud-service"}


def test_fs_tc_29_rag_end_to_end_over_sql(settings, publisher, clock, headers):
    """Index consumer + assessment consumer + staff API with RAG on (local store)."""
    from fastapi.testclient import TestClient

    from app import index_consumer
    from app.main import create_app
    from app.narratives.store import InMemoryNarrativeStore
    from insurance_common.llm import FakeLLMClient

    template = (
        "While driving on the Western Express Highway near Andheri a truck suddenly changed "
        "lanes without indicator and hit the left side of my car. The left doors and side mirror "
        "are badly damaged."
    )

    def respond(system, content):
        if "similar_claims" not in system:
            return {"category": "COLLISION", "severity": "LOW", "confidence": 0.9}
        cited = "[S1]" in content[0]["text"]
        return {
            "indicators": [
                {
                    "code": "NARRATIVE_REUSE",
                    "evidence_field": "similarity_score",
                    "detail": "same template",
                    "candidate_ref": "S1",
                }
            ]
            if cited
            else [],
            "explanation": "Compared with similar claims by reference only.",
        }

    rag = settings.model_copy(update={"rag_enabled": True, "narrative_cache_seconds": 0})
    store = InMemoryNarrativeStore()
    llm = FakeLLMClient(respond)
    app = create_app(settings=rag, publisher=publisher, clock=clock, llm=llm, narrative_store=store)
    with TestClient(app) as client:
        state = app.state
        index = index_consumer.make_handler(rag, state.session_factory, store, clock)
        assess = make_handler(rag, publisher, state.session_factory, llm, state.narrative_index)
        first = submitted("clm-1", customer_id="cust-1", description=template)
        second = submitted(
            "clm-2", customer_id="cust-2", description=template.replace("Andheri", "Borivali")
        )
        for event in (first, second):
            assert process_message(assess, event.model_dump_json().encode(), 1) == Outcome.ACK
            assert process_message(index, event.model_dump_json().encode(), 1) == Outcome.ACK

        staff = client.get("/api/v1/fraud/assessments/clm-2", headers=headers()).json()["latest"]
        assert staff["retrieval"] == {
            "status": "ok",
            "vectorizer_version": "hng-v1",
            "candidate_count": 1,
        }
        assert [i["code"] for i in staff["indicators"]] == ["NARRATIVE_REUSE"]
        body = str(staff)
        assert "clm-1" not in body and "cust-1" not in body and "Andheri" not in body
        # clm-1 was assessed before anything was indexed
        assert (
            client.get("/api/v1/fraud/assessments/clm-1", headers=headers()).json()["latest"][
                "retrieval"
            ]["status"]
            == "empty"
        )
        assert (
            client.get(
                "/api/v1/fraud/assessments/clm-2", headers=headers("cust-2", Role.CUSTOMER)
            ).status_code
            == 403
        )
        event = publisher.of_type("fraud.assessed")[-1].data
        assert "retrieval" not in event and "similar" not in str(event)
    app.state.engine.dispose()


def test_index_consumer_acknowledges_when_rag_disabled(app):
    from app import index_consumer
    from app.narratives.store import InMemoryNarrativeStore

    store = InMemoryNarrativeStore()
    handle = index_consumer.make_handler(app.state.settings, app.state.session_factory, store)
    assert process_message(handle, submitted().model_dump_json().encode(), 1) == Outcome.ACK
    assert store.items == {}
