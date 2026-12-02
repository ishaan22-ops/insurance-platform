"""Use cases (specs/business-rules.md). Agents decide; this layer derives signals, stores and
publishes. No FastAPI or SQL here."""

import logging
from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from pydantic import BaseModel, ValidationError

from app.agents.claim_classification import ClaimClassificationAgent, ClassificationInput
from app.agents.fraud_detection import FraudDetectionAgent, FraudInput
from app.models import Assessment, AssessmentRetrieval, ClaimSnapshot
from app.narratives.retriever import NarrativeRetriever, RetrievalResult
from app.repository import FraudRepository
from insurance_common.errors import NotFoundError
from insurance_common.events import Event, EventPublisher, publish_safely
from insurance_common.time import business_date

logger = logging.getLogger(__name__)

SERVICE_NAME = "fraud-service"
PRIOR_CLAIMS_WINDOW = timedelta(days=365)


class ClaimSubmittedData(BaseModel):
    claim_id: str
    customer_id: str
    claim_type: str
    claimed_amount: Decimal
    incident_date: date
    incident_time: time | None = None
    witness_count: int | None = None
    fir_provided: bool = False
    description: str
    policy_term_start_date: date
    idv: Decimal


class DocumentValidatedData(BaseModel):
    claim_id: str
    duplicate_count: int = 0


class FraudService:
    def __init__(
        self,
        repo: FraudRepository,
        publisher: EventPublisher,
        clock: Callable[[], datetime],
        classifier: ClaimClassificationAgent,
        detector: FraudDetectionAgent,
        retriever: NarrativeRetriever | None = None,
    ) -> None:
        self.repo = repo
        self.publisher = publisher
        self.clock = clock
        self.classifier = classifier
        self.detector = detector
        self.retriever = retriever  # None when RAG_ENABLED=false

    # --- events ----------------------------------------------------------------------------

    def handle_event(self, event: Event) -> None:
        handlers = {
            "claim.submitted": self._on_claim_submitted,
            "document.validated": self._on_document_validated,
        }
        handler = handlers.get(event.event_type)
        if handler is None:
            logger.info("ignoring unhandled event type", extra={"event": event.event_type})
            return
        if self.repo.is_processed(event.event_id):  # BR-FRS-01
            logger.info("duplicate event ignored", extra={"event_id": event.event_id})
            return
        published = handler(event)
        self.repo.mark_processed(event.event_id, event.event_type, self.clock())
        self.repo.commit()
        if published is not None:  # publish only after the commit (AR-06)
            self._publish(published)

    def _on_claim_submitted(self, event: Event) -> Assessment | None:
        data = _parse(ClaimSubmittedData, event.data)
        if self.repo.get_snapshot(data.claim_id) is None:
            self.repo.add_snapshot(
                ClaimSnapshot(
                    claim_id=data.claim_id,
                    customer_id=data.customer_id,
                    facts=event.data,
                    submitted_at=event.occurred_at,
                    duplicate_document_count=0,
                )
            )
        return self._assess(data.claim_id, "claim.submitted")

    def _on_document_validated(self, event: Event) -> Assessment | None:
        data = _parse(DocumentValidatedData, event.data)
        snapshot = self.repo.get_snapshot(data.claim_id)
        if snapshot is None:
            logger.warning("document event for unknown claim", extra={"claim_id": data.claim_id})
            return None
        if data.duplicate_count <= snapshot.duplicate_document_count:  # BR-FRS-05
            return None
        snapshot.duplicate_document_count = data.duplicate_count
        return self._assess(data.claim_id, "document.validated")

    # --- API use cases -----------------------------------------------------------------------

    def reassess(self, claim_id: str) -> Assessment:
        """BR-FRS-09."""
        if self.repo.get_snapshot(claim_id) is None:
            raise NotFoundError("Claim not known to fraud-service", "CLAIM_NOT_FOUND")
        assessment = self._assess(claim_id, "manual")
        self.repo.commit()
        self._publish(assessment)
        return assessment

    def history(self, claim_id: str) -> list[Assessment]:
        items = self.repo.assessments(claim_id)
        if not items:
            raise NotFoundError("No assessment for this claim", "ASSESSMENT_NOT_FOUND")
        return items

    # --- core --------------------------------------------------------------------------------

    def fraud_input(self, snapshot: ClaimSnapshot) -> tuple[ClaimSubmittedData, FraudInput]:
        """BR-FRS-03: derive the agent's signals from the stored claim facts."""
        data = _parse(ClaimSubmittedData, snapshot.facts)
        submitted = snapshot.submitted_at
        prior = self.repo.count_prior_claims(
            snapshot.customer_id, snapshot.claim_id, submitted - PRIOR_CLAIMS_WINDOW, submitted
        )
        return data, FraudInput(
            claim_type=data.claim_type,
            claimed_amount=data.claimed_amount,
            idv=data.idv,
            policy_age_days=(data.incident_date - data.policy_term_start_date).days,
            prior_claims_12m=prior,
            days_to_report=(business_date(submitted) - data.incident_date).days,
            fir_number="provided" if data.fir_provided else None,
            incident_hour=data.incident_time.hour if data.incident_time else None,
            witnesses=data.witness_count,
            duplicate_document_count=snapshot.duplicate_document_count,
            description=data.description,
        )

    def _assess(self, claim_id: str, trigger: str) -> Assessment:
        snapshot = self.repo.get_snapshot(claim_id)
        data, fraud_input = self.fraud_input(snapshot)
        classification = self.classifier.classify(
            ClassificationInput(
                claim_type=data.claim_type,
                claimed_amount=data.claimed_amount,
                idv=data.idv,
                description=data.description,
            )
        )
        fraud_input.classified_category = classification.category
        retrieval = self._retrieve(snapshot, data)
        fraud_input.similar_claims = retrieval.candidates
        fraud = self.detector.assess(fraud_input)

        assessment = Assessment(
            claim_id=claim_id,
            version=self.repo.next_version(claim_id),
            risk_score=fraud.risk_score,
            risk_level=fraud.risk_level,
            requires_review=fraud.requires_review,
            indicators=[
                {"code": i.code, "evidence_field": i.evidence_field, "detail": i.detail}
                for i in fraud.indicators
            ],
            category=classification.category,
            severity=classification.severity,
            classification_confidence=classification.confidence,
            explanation=fraud.explanation[:2000],
            source=fraud.source,
            classification_source=classification.source,
            model=fraud.model or classification.model,
            prompt_versions={
                "classification": classification.meta.get("prompt_version"),
                "fraud": fraud.meta.get("prompt_version"),
            },
            input_tokens=classification.input_tokens + fraud.input_tokens,
            output_tokens=classification.output_tokens + fraud.output_tokens,
            cost_usd=round(classification.cost_usd + fraud.cost_usd, 6),
            latency_ms=round(classification.latency_ms + fraud.latency_ms, 2),
            trigger=trigger,
            created_at=self.clock(),
        )
        self.repo.add_assessment(assessment)
        assessment.retrieval = AssessmentRetrieval(
            assessment_id=assessment.id,
            status=retrieval.status,
            vectorizer_version=retrieval.vectorizer_version,
            candidate_count=len(retrieval.candidates),
        )
        self.repo.add_retrieval(assessment.retrieval)
        logger.info(
            "claim assessed",
            extra={
                "event": "fraud.assessed",
                "claim_id": claim_id,
                "version": assessment.version,
                "risk_level": assessment.risk_level,
                "requires_review": assessment.requires_review,
                "source": assessment.source,
                "model": assessment.model,
                "input_tokens": assessment.input_tokens,
                "output_tokens": assessment.output_tokens,
                "cost_usd": assessment.cost_usd,
                "duration_ms": assessment.latency_ms,
                "rejected_indicators": fraud.rejected_indicators,
                "retrieval_status": retrieval.status,
                "retrieval_candidates": len(retrieval.candidates),
            },
        )
        return assessment

    def _retrieve(self, snapshot: ClaimSnapshot, data: ClaimSubmittedData) -> RetrievalResult:
        """BR-FRS-14/16. Retrieval only feeds the LLM, so rules-only assessments skip it."""
        if self.retriever is None:
            return RetrievalResult("disabled")
        if not self.detector.uses_llm:
            return RetrievalResult("skipped", self.retriever.version)
        return self.retriever.retrieve(snapshot.claim_id, snapshot.customer_id, data.description)

    def _publish(self, assessment: Assessment) -> None:
        snapshot = self.repo.get_snapshot(assessment.claim_id)
        publish_safely(
            self.publisher,
            Event(
                event_type="fraud.assessed",
                producer=SERVICE_NAME,
                data={  # BR-FRS-11: ids, scores and codes only
                    "claim_id": assessment.claim_id,
                    "customer_id": snapshot.customer_id,
                    "version": assessment.version,
                    "risk_score": assessment.risk_score,
                    "risk_level": assessment.risk_level,
                    "requires_review": assessment.requires_review,
                    "indicators": [i["code"] for i in assessment.indicators],
                    "category": assessment.category,
                    "severity": assessment.severity,
                    "source": assessment.source,
                    "trigger": assessment.trigger,
                },
            ),
        )


def _parse(model: type[BaseModel], raw: dict):
    try:
        return model.model_validate(raw)
    except ValidationError as exc:
        raise ValueError(f"malformed {model.__name__} payload") from exc
