"""Forgot password: email a 6-digit code, then swap it for a new password.

Asking for a code answers the same way whether or not the email has an account.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.models.password_reset import PasswordResetCode
from app.models.user import User
from app.services import mailer
from app.services.auth import AuthError, normalize_email, revoke_all_refresh_tokens
from app.services.rate_limit import record_login_success
from app.services.throttle import assert_allowed

CODE_MINUTES = 15
MAX_ATTEMPTS = 5
_WRONG = "That code is not right or has expired. Ask for a new one."


def _hash(user_id, code: str) -> str:
    return hmac.new(settings.secret_key.encode(), f"{user_id}:{code}".encode(), hashlib.sha256).hexdigest()


def request_code(db: Session, email: str, client_ip: str) -> None:
    if not mailer.mail_configured():
        raise AuthError("This server can't send email yet, so passwords can't be reset.", status_code=503)
    email = normalize_email(email)
    busy = "Too many requests. Try again in a while."
    assert_allowed("forgot-email", email, limit=3, window_seconds=900, message=busy)
    assert_allowed("forgot-ip", client_ip, limit=20, window_seconds=3600, message=busy)

    user = db.scalar(select(User).where(User.email == email, User.is_active.is_(True)))
    if user is None:
        return
    code = f"{secrets.randbelow(1_000_000):06d}"
    db.execute(delete(PasswordResetCode).where(PasswordResetCode.user_id == user.id))
    db.add(
        PasswordResetCode(
            user_id=user.id,
            code_hash=_hash(user.id, code),
            expires_at=datetime.now(UTC) + timedelta(minutes=CODE_MINUTES),
        )
    )
    db.commit()
    text, html_body = mailer.render_email(
        "Reset your password",
        [
            f"Your code is {code}",
            f"Type it into the app within {CODE_MINUTES} minutes. If you didn't ask for this, ignore this email.",
        ],
        plain=True,
    )
    mailer.send_email_background(mailer.Outgoing(user.email, "Your USplit password code", text, html_body))


def reset_password(db: Session, email: str, code: str, new_password: str) -> User:
    email = normalize_email(email)
    assert_allowed("reset-email", email, limit=10, window_seconds=900, message="Too many tries. Try again later.")
    user = db.scalar(select(User).where(User.email == email, User.is_active.is_(True)))
    row = db.scalar(select(PasswordResetCode).where(PasswordResetCode.user_id == user.id)) if user else None
    if row is None:
        raise AuthError(_WRONG, status_code=400)
    expires = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=UTC)
    if expires <= datetime.now(UTC) or row.attempts >= MAX_ATTEMPTS:
        db.delete(row)
        db.commit()
        raise AuthError(_WRONG, status_code=400)
    if not hmac.compare_digest(row.code_hash, _hash(user.id, code.strip())):
        row.attempts += 1
        db.commit()
        raise AuthError(_WRONG, status_code=400)

    # Also how someone who signs in with Google gets a password.
    user.password_hash = hash_password(new_password)
    db.delete(row)
    db.commit()
    revoke_all_refresh_tokens(db, user.id)
    record_login_success(user.email)
    return user
