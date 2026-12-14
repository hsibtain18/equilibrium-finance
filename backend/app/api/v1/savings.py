from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_ledger_writable
from app.db.session import get_db
from app.models.user import User
from app.schemas.v1_extra import SavingsContribute, SavingsCreate, SavingsPublic, SavingsUpdate
from app.services.auth import AuthError
from app.services.v1_features import (
    contribute_savings,
    create_savings,
    delete_savings,
    list_savings,
    update_savings,
    withdraw_savings,
)

router = APIRouter(prefix="/savings", tags=["savings"])


@router.get("", response_model=list[SavingsPublic])
def get_savings(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[SavingsPublic]:
    return list_savings(db, current_user.id)


@router.post("", response_model=SavingsPublic, status_code=201)
def post_savings(
    payload: SavingsCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> SavingsPublic:
    goal = create_savings(db, current_user.id, payload)
    items = list_savings(db, current_user.id)
    for item in items:
        if item.id == goal.id:
            return item
    return SavingsPublic.model_validate(goal)


@router.post("/{goal_id}/contribute", response_model=SavingsPublic)
def post_contribute(
    goal_id: UUID,
    payload: SavingsContribute,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> SavingsPublic:
    try:
        goal = contribute_savings(db, current_user.id, goal_id, payload)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    items = list_savings(db, current_user.id)
    for item in items:
        if item.id == goal.id:
            return item
    return SavingsPublic.model_validate(goal)


def _public(db: Session, user_id: UUID, goal_id: UUID, goal) -> SavingsPublic:
    for item in list_savings(db, user_id):
        if item.id == goal_id:
            return item
    return SavingsPublic.model_validate(goal)


@router.post("/{goal_id}/withdraw", response_model=SavingsPublic)
def post_withdraw(
    goal_id: UUID,
    payload: SavingsContribute,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> SavingsPublic:
    try:
        goal = withdraw_savings(db, current_user.id, goal_id, payload)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _public(db, current_user.id, goal.id, goal)


@router.patch("/{goal_id}", response_model=SavingsPublic)
def patch_savings(
    goal_id: UUID,
    payload: SavingsUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> SavingsPublic:
    try:
        goal = update_savings(db, current_user.id, goal_id, payload)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _public(db, current_user.id, goal.id, goal)


@router.delete("/{goal_id}", status_code=204)
def remove_savings(
    goal_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> None:
    try:
        delete_savings(db, current_user.id, goal_id)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
