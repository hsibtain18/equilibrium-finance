"""A signed-in user's own data: take a copy, clear it, or delete the account."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import forget_cached_user, get_current_user
from app.api.v1.auth import _client_ip
from app.core.security import verify_password
from app.db.session import get_db
from app.models.user import User
from app.services import data_export, data_reset
from app.services.auth import AuthError, normalize_email
from app.services.rate_limit import assert_login_allowed, record_login_failure, record_login_success

router = APIRouter(prefix="/me", tags=["my-data"])


class ConfirmIdentity(BaseModel):
    """The password, or the account email for people who only sign in with Google."""

    password: str | None = Field(default=None, max_length=128)
    email: str | None = Field(default=None, max_length=320)


def _confirm(request: Request, user: User, proof: ConfirmIdentity) -> None:
    """A stolen or left-open session alone must not be able to destroy data."""
    # 403, not 401: the app treats 401 as an expired session and would sign the user out.
    if not user.password_hash:
        if normalize_email(proof.email or "") != normalize_email(user.email):
            raise HTTPException(status_code=403, detail="Type your account email to confirm")
        return
    ip = _client_ip(request)
    try:
        assert_login_allowed(user.email, ip)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    if not proof.password or not verify_password(proof.password, user.password_hash):
        record_login_failure(user.email, ip)
        raise HTTPException(status_code=403, detail="That password is not right")
    record_login_success(user.email, ip)


@router.get("/export")
def export_my_data(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    name = f"equilibrium-data-{date.today().isoformat()}.zip"
    return Response(
        content=data_export.build_zip(db, current_user),
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename={name}", "Cache-Control": "no-store"},
    )


@router.post("/clear-data", status_code=204)
def clear_my_data(
    payload: ConfirmIdentity,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    _confirm(request, current_user, payload)
    data_reset.clear_own_data(db, current_user)
    forget_cached_user(current_user.id)


@router.post("/delete", status_code=204)
def delete_my_account(
    payload: ConfirmIdentity,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    _confirm(request, current_user, payload)
    user_id = current_user.id
    data_reset.delete_own_account(db, current_user)
    forget_cached_user(user_id)
