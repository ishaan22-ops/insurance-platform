"""HTTP layer only (specs/api-spec.md)."""

from datetime import datetime

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.models import Notification
from app.repository import SqlNotificationRepository
from app.service import NotificationService
from insurance_common.auth import Principal, get_principal
from insurance_common.db import get_session

router = APIRouter(prefix="/api/v1/notifications", tags=["notifications"])


class NotificationResponse(BaseModel):
    id: str
    category: str
    title: str
    body: str
    reference_type: str
    reference_id: str
    channel: str
    read: bool
    read_at: datetime | None
    created_at: datetime

    @classmethod
    def of(cls, n: Notification) -> "NotificationResponse":
        return cls(
            id=n.id,
            category=n.category,
            title=n.title,
            body=n.body,
            reference_type=n.reference_type,
            reference_id=n.reference_id,
            channel=n.channel,
            read=n.read_at is not None,
            read_at=n.read_at,
            created_at=n.created_at,
        )


class Inbox(BaseModel):
    items: list[NotificationResponse]
    unread_count: int


def build_service(state, session: Session) -> NotificationService:
    return NotificationService(SqlNotificationRepository(session), state.clock)


def get_service(request: Request, session: Session = Depends(get_session)) -> NotificationService:
    return build_service(request.app.state, session)


@router.get("", response_model=Inbox)
def inbox(
    unread_only: bool = False,
    limit: int = Query(default=50, ge=1, le=100),  # BR-NOT-09
    principal: Principal = Depends(get_principal),
    service: NotificationService = Depends(get_service),
) -> Inbox:
    items, unread = service.inbox(principal, unread_only, limit)
    return Inbox(items=[NotificationResponse.of(n) for n in items], unread_count=unread)


@router.post("/{notification_id}/read", response_model=NotificationResponse)
def mark_read(
    notification_id: str,
    principal: Principal = Depends(get_principal),
    service: NotificationService = Depends(get_service),
) -> NotificationResponse:
    return NotificationResponse.of(service.mark_read(principal, notification_id))
