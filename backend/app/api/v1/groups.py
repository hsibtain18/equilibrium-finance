from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_ledger_writable
from app.db.session import get_db
from app.models.user import User
from app.schemas.v1_extra import GroupCreate, GroupDetailPublic, GroupPublic, GroupSettle
from app.services.auth import AuthError
from app.services.gaps import group_detail, settle_group
from app.services.v1_features import create_group, list_groups

router = APIRouter(prefix="/groups", tags=["groups"])


@router.get("", response_model=list[GroupPublic])
def get_groups(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[GroupPublic]:
    return list_groups(db, current_user.id)


@router.post("", response_model=GroupPublic, status_code=201)
def post_group(
    payload: GroupCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> GroupPublic:
    try:
        group = create_group(db, current_user.id, payload)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    items = list_groups(db, current_user.id)
    for item in items:
        if item.id == group.id:
            return item
    return GroupPublic.model_validate(group)


@router.get("/{group_id}", response_model=GroupDetailPublic)
def get_group_detail(
    group_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> GroupDetailPublic:
    try:
        return group_detail(db, current_user.id, group_id)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/{group_id}/settle", response_model=GroupDetailPublic)
def post_group_settle(
    group_id: UUID,
    payload: GroupSettle,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> GroupDetailPublic:
    try:
        return settle_group(db, current_user.id, group_id, payload.note)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
