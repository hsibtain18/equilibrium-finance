from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_ledger_writable
from app.db.session import get_db
from app.models.user import User
from app.schemas.person_ledger import PersonHistory, PersonSettle
from app.schemas.v1_extra import PersonCreate, PersonPublic
from app.services.auth import AuthError
from app.services.person_ledger import person_history, settle_with_person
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
    return PersonPublic.model_validate(person)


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
