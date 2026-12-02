"""Use cases (specs/business-rules.md). No FastAPI or SQL here."""

import logging
import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Protocol

from pydantic import BaseModel, ValidationError

from app import templates as t
from app.models import ClaimRef, Notification
from insurance_common.auth import Principal, Role
from insurance_common.errors import ForbiddenError, NotFoundError
from insurance_common.events import Event

logger = logging.getLogger(__name__)


class NotificationRepository(Protocol):
    def get(self, notification_id: str) -> Notification | None: ...
    def list(self, recipient_id: str, unread_only: bool, limit: int) -> list[Notification]: ...
    def unread_count(self, recipient_id: str) -> int: ...
    def add(self, notification: Notification) -> None: ...
    def get_claim_ref(self, claim_id: str) -> ClaimRef | None: ...
    def add_claim_ref(self, ref: ClaimRef) -> None: ...
    def is_processed(self, event_id: str) -> bool: ...
    def mark_processed(self, event_id: str, event_type: str, at: datetime) -> None: ...
    def commit(self) -> None: ...


class NotificationNotFound(NotFoundError):
    def __init__(self) -> None:
        super().__init__("Notification not found", "NOTIFICATION_NOT_FOUND")


def recipient_for(principal: Principal) -> str:
    """BR-NOT-07: customers read their own inbox, adjusters/admins the shared staff queue."""
    if principal.role == Role.CUSTOMER:
        return principal.subject
    if principal.role in (Role.ADJUSTER, Role.ADMIN):
        return t.STAFF_QUEUE
    raise ForbiddenError("This account has no notification inbox")


class NotificationService:
    def __init__(self, repo: NotificationRepository, clock: Callable[[], datetime]) -> None:
        self.repo = repo
        self.clock = clock

    # --- events ----------------------------------------------------------------------------

    def handle_event(self, event: Event) -> None:
        handlers: dict[str, Callable[[dict], t.Message | None]] = {
            "customer.registered": lambda d: t.welcome(_parse(t.CustomerRegistered, d)),
            "policy.purchased": lambda d: t.policy_purchased(_parse(t.PolicyPurchased, d)),
            "policy.cancelled": lambda d: t.policy_cancelled(_parse(t.PolicyCancelled, d)),
            "policy.renewed": lambda d: t.policy_renewed(_parse(t.PolicyRenewed, d)),
            "claim.submitted": self._claim_submitted,
            "claim.status_changed": self._claim_status_changed,
            "fraud.assessed": self._fraud_assessed,
        }
        handler = handlers.get(event.event_type)
        if handler is None:
            logger.info("ignoring unhandled event type", extra={"event": event.event_type})
            return
        if self.repo.is_processed(event.event_id):  # BR-NOT-01
            logger.info("duplicate event ignored", extra={"event_id": event.event_id})
            return

        message = handler(event.data)
        now = self.clock()
        if message is not None:
            self.repo.add(
                Notification(
                    id=str(uuid.uuid4()),
                    recipient_id=message.recipient_id,
                    category=event.event_type,
                    title=message.title[:200],
                    body=message.body[:1000],
                    reference_type=message.reference_type,
                    reference_id=message.reference_id,
                    channel="IN_APP",
                    source_event_id=event.event_id,
                    created_at=now,
                )
            )
        self.repo.mark_processed(event.event_id, event.event_type, now)
        self.repo.commit()
        if message is not None:
            logger.info(
                "notification created",
                extra={"category": event.event_type, "reference_id": message.reference_id},
            )

    def _claim_submitted(self, data: dict) -> t.Message:
        e = _parse(t.ClaimSubmitted, data)
        if self.repo.get_claim_ref(e.claim_id) is None:
            self.repo.add_claim_ref(ClaimRef(claim_id=e.claim_id, claim_number=e.claim_number))
        return t.claim_submitted(e)

    def _claim_status_changed(self, data: dict) -> t.Message:
        e = _parse(t.ClaimStatusChanged, data)
        ref = self.repo.get_claim_ref(e.claim_id)
        return t.claim_status_changed(e, ref.claim_number if ref else None)

    def _fraud_assessed(self, data: dict) -> t.Message | None:
        e = _parse(t.FraudAssessed, data)
        if not e.requires_review:
            return None
        ref = self.repo.get_claim_ref(e.claim_id)
        if ref is not None and ref.fraud_alerted:  # BR-NOT-03: one alert per claim
            return None
        if ref is None:
            ref = ClaimRef(claim_id=e.claim_id, claim_number="", fraud_alerted=False)
            self.repo.add_claim_ref(ref)
        ref.fraud_alerted = True
        return t.fraud_alert(e, ref.claim_number or None)

    # --- API ---------------------------------------------------------------------------------

    def inbox(
        self, principal: Principal, unread_only: bool, limit: int
    ) -> tuple[list[Notification], int]:
        recipient = recipient_for(principal)
        return self.repo.list(recipient, unread_only, limit), self.repo.unread_count(recipient)

    def mark_read(self, principal: Principal, notification_id: str) -> Notification:
        notification = self.repo.get(notification_id)
        if notification is None or notification.recipient_id != recipient_for(principal):
            raise NotificationNotFound()
        if notification.read_at is None:  # BR-NOT-08
            notification.read_at = self.clock()
            self.repo.commit()
        return notification


def _parse(model: type[BaseModel], raw: dict):
    try:
        return model.model_validate(raw)
    except ValidationError as exc:
        raise ValueError(f"malformed {model.__name__} payload") from exc
