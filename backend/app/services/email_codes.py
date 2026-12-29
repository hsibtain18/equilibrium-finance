"""Six-digit codes sent by email. One live code per person and purpose."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.password_reset import PasswordResetCode
from app.services.auth import AuthError

CODE_MINUTES = 15
MAX_ATTEMPTS = 5
WRONG_CODE = "That code is not right or has expired. Ask for a new one."


def _hash(user_id: UUID, purpose: str, code: str) -> str:
    # Codes for a new password were hashed without a purpose before there were others.
    scope = "" if purpose == "reset" else f"{purpose}:"
    return hmac.new(settings.secret_key.encode(), f"{scope}{user_id}:{code}".encode(), hashlib.sha256).hexdigest()


def new_code(db: Session, user_id: UUID, purpose: str) -> str:
    """Replaces any earlier code. The caller commits and sends it."""
    code = f"{secrets.randbelow(1_000_000):06d}"
    db.execute(
        delete(PasswordResetCode).where(PasswordResetCode.user_id == user_id, PasswordResetCode.purpose == purpose)
    )
    db.add(
        PasswordResetCode(
            user_id=user_id,
            purpose=purpose,
            code_hash=_hash(user_id, purpose, code),
            expires_at=datetime.now(UTC) + timedelta(minutes=CODE_MINUTES),
        )
    )
    return code


def use_code(db: Session, user_id: UUID | None, purpose: str, code: str) -> None:
    """Spends the code, or raises. The caller commits the change it unlocks."""
    row = (
        db.scalar(
            select(PasswordResetCode)
            .where(PasswordResetCode.user_id == user_id, PasswordResetCode.purpose == purpose)
            .with_for_update()
        )
        if user_id
        else None
    )
    if row is None:
        raise AuthError(WRONG_CODE, status_code=400)
    expires = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=UTC)
    if expires <= datetime.now(UTC) or row.attempts >= MAX_ATTEMPTS:
        db.delete(row)
        db.commit()
        raise AuthError(WRONG_CODE, status_code=400)
    if not hmac.compare_digest(row.code_hash, _hash(user_id, purpose, code.strip())):
        row.attempts += 1
        db.commit()
        raise AuthError(WRONG_CODE, status_code=400)
    db.delete(row)
