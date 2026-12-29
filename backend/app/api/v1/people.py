from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_ledger_writable
from app.db.session import get_db
from app.models.user import User
from app.schemas.person_ledger import PersonHistory, PersonSettle, ReminderPreview, ReminderResult
from app.schemas.v1_extra import PersonCreate, PersonPublic
from app.services.auth import AuthError
from app.services.person_ledger import person_history, settle_with_person
from app.services.reminders import remind_person, reminder_preview
from app.services.shared_view import friend_avatars, person_public
from app.services.v1_features import create_person, list_people

router = APIRouter(prefix="/people", tags=["people"])


@router.get("", response_model=list[PersonPublic])
def get_people(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[PersonPublic]:
    return list_people(db, current_user.id)


@router.post("", response_model=PersonPublic, status_code=201)
def post_person(
    payload: PersonCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> PersonPublic:
    try:
        person = create_person(db, current_user.id, payload)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return person_public(person, friend_avatars(db, current_user.id))


@router.get("/{person_id}/history", response_model=PersonHistory)
def get_person_history(
    person_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PersonHistory:
    try:
        return person_history(db, current_user, person_id)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("/{person_id}/reminder", response_model=ReminderPreview)
def get_person_reminder(
    person_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ReminderPreview:
    """The open bills they owe you as a numbered list, with the WhatsApp message. Sends nothing."""
    try:
        return reminder_preview(db, current_user, person_id)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/{person_id}/remind", response_model=ReminderResult)
def post_person_remind(
    person_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> ReminderResult:
    """Send the reminder in the app and by email. Friends on the app only; once per 24 hours."""
    try:
        return remind_person(db, current_user, person_id)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/{person_id}/settle", response_model=PersonHistory)
def post_person_settle(
    person_id: UUID,
    payload: PersonSettle,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> PersonHistory:
    try:
        return settle_with_person(db, current_user, person_id, payload)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
