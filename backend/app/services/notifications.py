"""In-app notifications."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.audit import AppNotification
from app.schemas.v1_extra import NotificationPublic
from app.services.auth import AuthError


def list_notifications(db: Session, user_id: UUID) -> list[NotificationPublic]:
    rows = db.scalars(
        select(AppNotification)
        .where(AppNotification.user_id == user_id)
        .order_by(AppNotification.created_at.desc())
        .limit(50)
    ).all()
    return [NotificationPublic.model_validate(n) for n in rows]


def mark_notification_read(db: Session, user_id: UUID, notif_id: UUID) -> NotificationPublic:
    n = db.scalar(
        select(AppNotification).where(AppNotification.id == notif_id, AppNotification.user_id == user_id)
    )
    if n is None:
        raise AuthError("Notification not found", status_code=404)
    n.is_read = True
    db.commit()
    db.refresh(n)
    return NotificationPublic.model_validate(n)


def register_push_stub(db: Session, user_id: UUID, endpoint: str) -> NotificationPublic:
    n = AppNotification(
        user_id=user_id,
        title="Push enabled",
        body=f"Device registered (stub): {endpoint[:64]}",
        kind="push",
    )
    db.add(n)
    db.commit()
    db.refresh(n)
    return NotificationPublic.model_validate(n)
