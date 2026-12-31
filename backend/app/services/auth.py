from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.countries import normalize_country
from app.core.security import (
    create_access_token,
    create_refresh_token_value,
    hash_password,
    hash_refresh_token,
    refresh_expiry,
    verify_password,
)
from app.models.refresh_token import RefreshToken
from app.models.settings import PushSubscription
from app.models.user import User
from app.schemas.auth import TokenResponse


class AuthError(Exception):
    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def normalize_email(email: str) -> str:
    return email.strip().lower()


def issue_tokens(db: Session, user: User) -> TokenResponse:
    refresh_plain = create_refresh_token_value()
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_refresh_token(refresh_plain),
            expires_at=refresh_expiry(),
        )
    )
    db.commit()
    return TokenResponse(
        access_token=create_access_token(subject=user.id),
        refresh_token=refresh_plain,
    )


def rotate_refresh_token(db: Session, refresh_token: str) -> TokenResponse:
    token_hash = hash_refresh_token(refresh_token)
    row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    now = datetime.now(UTC)
    if row is None or row.revoked_at is not None:
        raise AuthError("Invalid refresh token", status_code=401)
    expires = row.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    if expires <= now:
        row.revoked_at = now
        db.commit()
        raise AuthError("Refresh token expired", status_code=401)

    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        raise AuthError("Account is disabled", status_code=403)

    row.revoked_at = now
    db.flush()
    return issue_tokens(db, user)


def revoke_refresh_token(db: Session, refresh_token: str) -> RefreshToken | None:
    """Revoke one refresh token; return the row (even if already revoked) for user lookup."""
    token_hash = hash_refresh_token(refresh_token)
    row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    if row is None:
        return None
    if row.revoked_at is None:
        row.revoked_at = datetime.now(UTC)
        db.commit()
    return row


def revoke_all_refresh_tokens(db: Session, user_id) -> None:
    now = datetime.now(UTC)
    rows = db.scalars(
        select(RefreshToken).where(
            RefreshToken.user_id == user_id,
            RefreshToken.revoked_at.is_(None),
        )
    ).all()
    for row in rows:
        row.revoked_at = now
    # Signed out everywhere, so no phone should keep getting this person's alerts.
    phones = db.execute(delete(PushSubscription).where(PushSubscription.user_id == user_id)).rowcount
    if rows or phones:
        db.commit()


def logout_session(db: Session, *, refresh_token: str | None, user_id=None) -> None:
    """
    Revoke the presented refresh token and all tokens for that user.

    Prefer user_id from a valid access token; otherwise derive user from the refresh row
    so expired access tokens still wipe the whole refresh family.
    """
    owner_id = user_id
    if refresh_token:
        row = revoke_refresh_token(db, refresh_token)
        if owner_id is None and row is not None:
            owner_id = row.user_id
    if owner_id is not None:
        revoke_all_refresh_tokens(db, owner_id)


def register_user(
    db: Session,
    *,
    email: str,
    password: str,
    full_name: str | None,
    country_code: str = "PK",
) -> tuple[User, TokenResponse]:
    normalized = normalize_email(email)
    existing = db.scalar(select(User).where(User.email == normalized))
    if existing is not None:
        raise AuthError("Email already registered", status_code=409)

    from app.services import mailer

    # Without email set up (local development) nobody could ever confirm, so don't ask.
    ask = mailer.mail_configured()
    user = User(
        email=normalized,
        email_verified=not ask,
        password_hash=hash_password(password),
        full_name=full_name.strip() if full_name else None,
        country_code=normalize_country(country_code),
    )
    db.add(user)
    db.flush()
    tokens = issue_tokens(db, user)
    db.refresh(user)
    if ask:
        from app.services.email_verification import send_code  # local imports: avoid a cycle

        try:
            send_code(db, user)
        except AuthError:  # asked too often: the account still exists, and the app can ask again
            pass
    else:
        from app.services.friends import claim_requests_for_new_user
        from app.services.welcome import send_welcome

        send_welcome(db, user)
        claim_requests_for_new_user(db, user)
    return user, tokens


def authenticate_user(db: Session, *, email: str, password: str) -> tuple[User, TokenResponse]:
    normalized = normalize_email(email)
    user = db.scalar(select(User).where(User.email == normalized))
    if (
        user is None
        or user.password_hash is None
        or not verify_password(password, user.password_hash)
    ):
        raise AuthError("Invalid email or password", status_code=401)
    if not user.is_active:
        raise AuthError("Account is disabled", status_code=403)
    tokens = issue_tokens(db, user)
    return user, tokens
