from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_ledger_writable
from app.db.session import get_db
from app.models.user import User
from app.schemas.v1_extra import (
    NotificationPublic,
    OfflineDraftCreate,
    OfflineDraftPublic,
    PushRegister,
    PushUnregister,
)
from app.services.auth import AuthError
from app.services.notifications import list_notifications, mark_notification_read
from app.services.offline_drafts import (
    has_queued_drafts,
    list_offline_drafts,
    push_offline_drafts,
    queue_offline_draft,
)
from app.services.push import register_device, unregister_device

router = APIRouter(tags=["platform"])


@router.get("/notifications", response_model=list[NotificationPublic])
def get_notifications(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[NotificationPublic]:
    return list_notifications(db, current_user.id)


@router.post("/notifications/{notif_id}/read", response_model=NotificationPublic)
def read_notification(
    notif_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> NotificationPublic:
    try:
        return mark_notification_read(db, current_user.id, notif_id)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("/offline-drafts", response_model=list[OfflineDraftPublic])
def get_drafts(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[OfflineDraftPublic]:
    return list_offline_drafts(db, current_user.id)


@router.post("/offline-drafts", response_model=OfflineDraftPublic, status_code=201)
def post_draft(
    payload: OfflineDraftCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> OfflineDraftPublic:
    try:
        draft = queue_offline_draft(db, current_user.id, payload)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return OfflineDraftPublic.model_validate(draft)


@router.post("/offline-drafts/push")
def post_push_drafts(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    # The app calls this every time it starts, so with nothing waiting there is nothing to refuse.
    if has_queued_drafts(db, current_user.id):
        require_ledger_writable(db, current_user)
    try:
        return push_offline_drafts(db, current_user.id)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/push/register", status_code=204)
def post_push_register(
    payload: PushRegister,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    register_device(db, current_user.id, payload.endpoint, lang=payload.lang)


@router.post("/push/unregister", status_code=204)
def post_push_unregister(
    payload: PushUnregister,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    unregister_device(db, current_user.id, payload.endpoint)
