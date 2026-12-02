"""Use cases and business rules (specs/business-rules.md). No FastAPI or SQL here."""

import logging
import random
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from pydantic import ValidationError

from app import domain
from app.domain import ClaimStatus, ClaimType, FraudReviewStatus, ReviewOutcome
from app.models import Claim, ClaimDocument, StatusHistory
from app.policy_client import PolicyClient
from app.repository import ClaimRepository
from app.schemas import ClaimSubmission, DocumentValidatedData, FraudAssessedData
from insurance_common.api_types import money_str
from insurance_common.auth import Principal
from insurance_common.events import Event, EventPublisher, publish_safely
from insurance_common.time import business_date

logger = logging.getLogger(__name__)

SERVICE_NAME = "claim-service"


@dataclass(frozen=True)
class FraudThresholds:
    """BR-FRD-01 thresholds, injected from configuration."""

    amount: Decimal = Decimal("100000")
    score: float = 0.70


class ClaimService:
    def __init__(
        self,
        repo: ClaimRepository,
        publisher: EventPublisher,
        clock: Callable[[], datetime],
        thresholds: FraudThresholds,
        policy_client: PolicyClient | None = None,
        rng: random.Random | None = None,
    ) -> None:
        self.repo = repo
        self.publisher = publisher
        self.clock = clock
        self.thresholds = thresholds
        self.policy_client = policy_client
        self.rng = rng or random.SystemRandom()

    # --- submission ----------------------------------------------------------------------

    def submit(self, principal: Principal, data: ClaimSubmission, bearer_token: str) -> Claim:
        if self.policy_client is None:
            raise RuntimeError("ClaimService.submit requires a policy client")
        policy = self.policy_client.get_policy(data.policy_id, bearer_token)
        if policy is None or policy.customer_id != principal.subject:  # BR-CLM-01
            raise domain.rule("POLICY_NOT_FOUND", "Policy not found")

        now = self.clock()
        term = domain.check_submission(
            policy,
            data.claim_type,
            data.incident_date,
            data.claimed_amount,
            data.fir_number,
            business_date(now),
        )
        # BR-CLM-08
        if self.repo.find_open_duplicate(policy.id, data.incident_date, data.claim_type.value):
            raise domain.DuplicateClaim()

        # BR-FRD-01a
        review = (
            FraudReviewStatus.PENDING
            if data.claimed_amount > self.thresholds.amount
            else FraudReviewStatus.NOT_REQUIRED
        )
        claim = Claim(
            id=str(uuid.uuid4()),
            claim_number=self._new_claim_number(now),
            customer_id=principal.subject,
            policy_id=policy.id,
            policy_number=policy.policy_number,
            vehicle_registration_number=policy.registration_number,
            policy_term_start_date=term.start_date,
            idv=term.idv,
            claim_type=data.claim_type.value,
            incident_date=data.incident_date,
            incident_time=data.incident_time,
            witness_count=data.witness_count,
            incident_location=data.incident_location,
            description=data.description,
            claimed_amount=data.claimed_amount,
            fir_number=data.fir_number,
            status=ClaimStatus.SUBMITTED.value,
            fraud_review_status=review.value,
            created_at=now,
            updated_at=now,
        )
        claim.history.append(_history(None, ClaimStatus.SUBMITTED, principal, None, now))
        self.repo.add(claim)
        logger.info(
            "claim submitted",
            extra={"event": "claim.submitted", "claim_id": claim.id, "policy_id": claim.policy_id},
        )
        self._publish(
            "claim.submitted",
            {
                "claim_id": claim.id,
                "claim_number": claim.claim_number,
                "customer_id": claim.customer_id,
                "policy_id": claim.policy_id,
                "vehicle_registration_number": claim.vehicle_registration_number,
                "claim_type": claim.claim_type,
                "claimed_amount": money_str(claim.claimed_amount),
                "incident_date": claim.incident_date.isoformat(),
                "incident_time": _hhmm(claim.incident_time),
                "witness_count": claim.witness_count,
                "fir_provided": claim.fir_number is not None,
                "description": claim.description,
                "policy_term_start_date": claim.policy_term_start_date.isoformat(),
                "idv": money_str(claim.idv),
            },
        )
        return claim

    def _new_claim_number(self, now: datetime) -> str:
        """BR-CLM-10."""
        year = business_date(now).year
        while True:
            number = f"CLM-{year}-{self.rng.randint(0, 999_999):06d}"
            if not self.repo.number_exists(number):
                return number

    # --- read ----------------------------------------------------------------------------

    def get(self, principal: Principal, claim_id: str) -> Claim:
        claim = self.repo.get(claim_id)
        # BR-CLM-15: 404 rather than 403 for other customers' claims.
        if claim is None or (not principal.is_staff() and claim.customer_id != principal.subject):
            raise domain.ClaimNotFound()
        return claim

    def list(self, principal: Principal, status: ClaimStatus | None) -> list[Claim]:
        owner = None if principal.is_staff() else principal.subject
        return self.repo.list(owner, status)

    # --- adjuster actions ----------------------------------------------------------------

    def transition(
        self,
        principal: Principal,
        claim_id: str,
        target: ClaimStatus,
        reason: str | None,
        approved_amount: Decimal | None,
    ) -> Claim:
        claim = self.get(principal, claim_id)
        current = ClaimStatus(claim.status)
        if target not in domain.TRANSITIONS[current]:  # BR-CLM-11
            raise domain.rule(
                "INVALID_STATUS_TRANSITION", f"Cannot move a claim from {current} to {target}"
            )
        if target == ClaimStatus.REJECTED and (not reason or len(reason) < 3):  # BR-CLM-05
            raise domain.rule("REASON_REQUIRED", "A reason (3+ characters) is required to reject")
        if target == ClaimStatus.APPROVED:
            approved_amount = self._check_approval(claim, approved_amount)
            claim.approved_amount = approved_amount
        self._apply(claim, target, principal, reason)
        return claim

    def _check_approval(self, claim: Claim, approved_amount: Decimal | None) -> Decimal:
        """BR-CLM-13, guards in the documented order."""
        if claim.fraud_assessed_at is None:
            raise domain.rule(
                "FRAUD_ASSESSMENT_PENDING", "The fraud assessment has not been received yet"
            )
        if claim.fraud_review_status == FraudReviewStatus.PENDING:
            raise domain.rule(
                "FRAUD_REVIEW_REQUIRED", "A fraud review must be cleared before approval"
            )
        if domain.fir_required(ClaimType(claim.claim_type), claim.claimed_amount) and not any(
            d.document_type == "FIR" and d.is_valid for d in claim.documents
        ):
            raise domain.rule("FIR_DOCUMENT_REQUIRED", "A valid FIR document is required")
        amount = claim.claimed_amount if approved_amount is None else approved_amount
        if not Decimal("0") < amount <= claim.claimed_amount:
            raise domain.rule(
                "INVALID_APPROVED_AMOUNT",
                "Approved amount must be positive and not exceed the claimed amount",
            )
        return amount

    def fraud_review(
        self, principal: Principal, claim_id: str, outcome: ReviewOutcome, notes: str
    ) -> Claim:
        """BR-FRD-01c."""
        claim = self.get(principal, claim_id)
        if (
            claim.fraud_review_status != FraudReviewStatus.PENDING
            or ClaimStatus(claim.status) not in domain.UNDECIDED_STATUSES
        ):
            raise domain.rule("FRAUD_REVIEW_NOT_PENDING", "No fraud review is pending")

        claim.fraud_review_notes = notes
        claim.fraud_reviewed_by = principal.subject
        logger.info("fraud review recorded", extra={"claim_id": claim.id, "outcome": outcome.value})
        if outcome == ReviewOutcome.CLEARED:
            claim.fraud_review_status = FraudReviewStatus.CLEARED.value
            claim.updated_at = self.clock()
            self.repo.commit()
        else:
            claim.fraud_review_status = FraudReviewStatus.CONFIRMED_FRAUD.value
            self._apply(claim, ClaimStatus.REJECTED, principal, notes)
        return claim

    def _apply(
        self, claim: Claim, target: ClaimStatus, principal: Principal, reason: str | None
    ) -> None:
        now = self.clock()
        previous = ClaimStatus(claim.status)
        claim.status = target.value
        if target in (ClaimStatus.APPROVED, ClaimStatus.REJECTED):
            claim.decision_reason = reason
        claim.updated_at = now
        claim.history.append(_history(previous, target, principal, reason, now))  # BR-CLM-14
        self.repo.commit()
        logger.info(
            "claim status changed",
            extra={"event": "claim.status_changed", "claim_id": claim.id, "to_status": target},
        )
        self._publish(
            "claim.status_changed",
            {
                "claim_id": claim.id,
                "customer_id": claim.customer_id,
                "from_status": previous.value,
                "to_status": target.value,
                "actor_id": principal.subject,
                "reason": reason,
            },
        )

    # --- events consumed -----------------------------------------------------------------

    def handle_event(self, event: Event) -> None:
        """Idempotent dispatch (BR-CLM-16). Raises on malformed payloads so the consumer
        retries and then dead-letters them."""
        handlers = {
            "fraud.assessed": self._on_fraud_assessed,
            "document.validated": self._on_document_validated,
        }
        handler = handlers.get(event.event_type)
        if handler is None:
            logger.info("ignoring unhandled event type", extra={"event": event.event_type})
            return
        if self.repo.is_processed(event.event_id):
            logger.info("duplicate event ignored", extra={"event_id": event.event_id})
            return
        handler(event.data)
        self.repo.mark_processed(event.event_id, event.event_type, self.clock())
        self.repo.commit()

    def _claim_for_event(self, claim_id: str, event_type: str) -> Claim | None:
        claim = self.repo.get(claim_id)
        if claim is None:
            logger.warning(
                "event for unknown claim", extra={"event": event_type, "claim_id": claim_id}
            )
        return claim

    def _on_fraud_assessed(self, raw: dict) -> None:
        data = _parse(FraudAssessedData, raw)
        claim = self._claim_for_event(data.claim_id, "fraud.assessed")
        if claim is None:
            return
        now = self.clock()
        claim.fraud_assessed_at = now
        claim.fraud_risk_score = data.risk_score
        claim.fraud_risk_level = data.risk_level
        claim.fraud_source = data.source
        claim.category = data.category
        claim.severity = data.severity
        claim.updated_at = now
        # BR-FRD-01b: escalate only, and only while the claim is undecided.
        escalate = data.requires_review or data.risk_score >= self.thresholds.score
        if (
            escalate
            and ClaimStatus(claim.status) in domain.UNDECIDED_STATUSES
            and claim.fraud_review_status == FraudReviewStatus.NOT_REQUIRED
        ):
            claim.fraud_review_status = FraudReviewStatus.PENDING.value
            logger.info("fraud review required", extra={"claim_id": claim.id})

    def _on_document_validated(self, raw: dict) -> None:
        data = _parse(DocumentValidatedData, raw)
        claim = self._claim_for_event(data.claim_id, "document.validated")
        if claim is None:
            return
        document = self.repo.get_document(data.document_id)
        if document is None:
            document = ClaimDocument(document_id=data.document_id, claim_id=claim.id)
            claim.documents.append(document)
        document.document_type = data.document_type
        document.is_valid = data.is_valid
        document.issues = list(data.issues)
        document.received_at = self.clock()
        claim.updated_at = document.received_at

    def _publish(self, event_type: str, data: dict) -> None:
        publish_safely(
            self.publisher, Event(event_type=event_type, producer=SERVICE_NAME, data=data)
        )


def _hhmm(value) -> str | None:
    return value.strftime("%H:%M") if value else None


def _parse(model, raw: dict):
    try:
        return model.model_validate(raw)
    except ValidationError as exc:
        raise ValueError(f"malformed {model.__name__} payload") from exc


def _history(
    from_status: ClaimStatus | None,
    to_status: ClaimStatus,
    principal: Principal,
    reason: str | None,
    now: datetime,
) -> StatusHistory:
    return StatusHistory(
        from_status=from_status.value if from_status else None,
        to_status=to_status.value,
        actor_id=principal.subject,
        actor_role=principal.role.value,
        reason=reason,
        created_at=now,
    )
