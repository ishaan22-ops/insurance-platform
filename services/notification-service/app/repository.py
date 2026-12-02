from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import ClaimRef, Notification, ProcessedEvent


class SqlNotificationRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, notification_id: str) -> Notification | None:
        return self.session.get(Notification, notification_id)

    def list(self, recipient_id: str, unread_only: bool, limit: int) -> list[Notification]:
        stmt = select(Notification).where(Notification.recipient_id == recipient_id)
        if unread_only:
            stmt = stmt.where(Notification.read_at.is_(None))
        stmt = stmt.order_by(Notification.created_at.desc(), Notification.id).limit(limit)
        return list(self.session.scalars(stmt))

    def unread_count(self, recipient_id: str) -> int:
        stmt = (
            select(func.count())
            .select_from(Notification)
            .where(Notification.recipient_id == recipient_id, Notification.read_at.is_(None))
        )
        return self.session.scalar(stmt) or 0

    def add(self, notification: Notification) -> None:
        self.session.add(notification)

    def get_claim_ref(self, claim_id: str) -> ClaimRef | None:
        return self.session.get(ClaimRef, claim_id)

    def add_claim_ref(self, ref: ClaimRef) -> None:
        self.session.add(ref)

    def is_processed(self, event_id: str) -> bool:
        return self.session.get(ProcessedEvent, event_id) is not None

    def mark_processed(self, event_id: str, event_type: str, at: datetime) -> None:
        self.session.add(ProcessedEvent(event_id=event_id, event_type=event_type, processed_at=at))

    def commit(self) -> None:
        self.session.commit()
