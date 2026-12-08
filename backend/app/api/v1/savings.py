from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_ledger_writable
from app.db.session import get_db
from app.models.user import User
from app.schemas.v1_extra import SavingsContribute, SavingsCreate, SavingsPublic
from app.services.auth import AuthError
from app.services.v1_features import contribute_savings, create_savings, list_savings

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
