from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.v1_extra import InvitePublic, SettingsPublic, SettingsUpdate
from app.services.auth import AuthError
from app.services.gaps import list_invites, queue_invite, settings_public, update_settings

router = APIRouter(tags=["settings"])


@router.get("/settings", response_model=SettingsPublic)
def get_settings(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> SettingsPublic:
    return settings_public(db, current_user)


@router.patch("/settings", response_model=SettingsPublic)
def patch_settings(
    payload: SettingsUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> SettingsPublic:
    return update_settings(db, current_user, payload)


@router.get("/invites", response_model=list[InvitePublic])
def get_invites(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[InvitePublic]:
    return list_invites(db, current_user.id)


@router.post("/people/{person_id}/invite", response_model=InvitePublic, status_code=201)
def post_invite(
    person_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> InvitePublic:
    try:
        return queue_invite(db, current_user.id, person_id)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
