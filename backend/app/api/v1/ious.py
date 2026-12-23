from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_ledger_writable
from app.db.session import get_db
from app.models.user import User
from app.schemas.v1_extra import FriendRecordedDebt, IouCreate, IouPublic, SettleIou
from app.services.auth import AuthError
from app.services.person_ledger import friend_recorded_debts
from app.services.v1_features import create_iou, list_ious, settle_iou

router = APIRouter(prefix="/ious", tags=["ious"])


@router.get("", response_model=list[IouPublic])
def get_ious(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[IouPublic]:
    return list_ious(db, current_user.id)


@router.get("/recorded-by-friends", response_model=list[FriendRecordedDebt])
def get_recorded_by_friends(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[FriendRecordedDebt]:
    return friend_recorded_debts(db, current_user)


@router.post("", response_model=IouPublic, status_code=201)
def post_iou(
    payload: IouCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> IouPublic:
    try:
        iou = create_iou(db, current_user.id, payload)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    items = list_ious(db, current_user.id)
    for item in items:
        if item.id == iou.id:
            return item
    return IouPublic.model_validate(iou)


@router.post("/{iou_id}/settle", response_model=IouPublic)
def post_settle(
    iou_id: UUID,
    payload: SettleIou,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> IouPublic:
    try:
        iou = settle_iou(db, current_user.id, iou_id, payload)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    items = list_ious(db, current_user.id)
    for item in items:
        if item.id == iou.id:
            return item
    return IouPublic.model_validate(iou)
