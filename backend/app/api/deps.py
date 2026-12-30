from __future__ import annotations

import time
from uuid import UUID

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError
from sqlalchemy import inspect as sa_inspect
from sqlalchemy import select
from sqlalchemy.orm import Session, make_transient_to_detached

from app.core.config import settings
from app.core.security import decode_access_token
from app.db.session import SAFE_METHODS, get_db
from app.models.user import User

bearer_scheme = HTTPBearer(auto_error=True)

UNVERIFIED_MESSAGE = "Enter the code we emailed you to finish signing up."


def _open_while_unverified(path: str) -> bool:
    """Signing in and out, the emailed code itself and removing the account."""
    return path.startswith((f"{settings.api_prefix}/auth/", f"{settings.api_prefix}/me/delete"))


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    try:
        payload = decode_access_token(credentials.credentials)
        user_id = UUID(str(payload["sub"]))
    except (JWTError, KeyError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired token") from exc

    reading = request.method in SAFE_METHODS
    if reading and (cached := _cached_user(db, user_id)) is not None:
        return cached

    user = db.scalar(select(User).where(User.id == user_id))
    if user is None or not user.is_active:
        _USER_CACHE.pop(user_id, None)
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    # Sign-up takes two steps: until the code proves the address is theirs, the account stays shut.
    if not user.email_verified and not _open_while_unverified(request.url.path):
        raise HTTPException(status_code=403, detail=UNVERIFIED_MESSAGE)
    _USER_CACHE[user_id] = (time.monotonic() + USER_CACHE_TTL, _snapshot(user))
    return user


# Reads skip the per-request user lookup (a full database round trip) for a short
# while. Writes always load the user fresh, so a deactivated account can't change
# anything, and a stale name on a read lasts at most USER_CACHE_TTL seconds.
USER_CACHE_TTL = 30.0
_USER_CACHE: dict[UUID, tuple[float, dict]] = {}


def _snapshot(user: User) -> dict:
    return {attr.key: getattr(user, attr.key) for attr in sa_inspect(User).column_attrs}


def _cached_user(db: Session, user_id: UUID) -> User | None:
    hit = _USER_CACHE.get(user_id)
    # An unconfirmed snapshot is never reused: the code may have been entered a moment ago.
    if hit is None or hit[0] < time.monotonic() or not hit[1]["email_verified"]:
        return None
    detached = User(**hit[1])
    make_transient_to_detached(detached)
    return db.merge(detached, load=False)


def forget_cached_user(user_id: UUID) -> None:
    _USER_CACHE.pop(user_id, None)


def require_ledger_writable(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> User:
    """Reject create/edit while sample data is active."""
    from app.services.auth import AuthError
    from app.services.sample_data import assert_ledger_writable

    try:
        assert_ledger_writable(db, current_user)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return current_user
