from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import (
    create_access_token,
    create_refresh_token_value,
    hash_password,
    hash_refresh_token,
    refresh_expiry,
    verify_password,
)
from app.models.refresh_token import RefreshToken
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


def revoke_refresh_token(db: Session, refresh_token: str) -> None:
    token_hash = hash_refresh_token(refresh_token)
    row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    if row is None:
        return
    if row.revoked_at is None:
        row.revoked_at = datetime.now(UTC)
        db.commit()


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
    if rows:
        db.commit()


def register_user(
    db: Session,
    *,
    email: str,
    password: str,
    full_name: str | None,
) -> tuple[User, TokenResponse]:
    normalized = normalize_email(email)
    existing = db.scalar(select(User).where(User.email == normalized))
    if existing is not None:
        raise AuthError("Email already registered", status_code=409)

    user = User(
        email=normalized,
        password_hash=hash_password(password),
        full_name=full_name.strip() if full_name else None,
    )
    db.add(user)
    db.flush()
    tokens = issue_tokens(db, user)
    db.refresh(user)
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
