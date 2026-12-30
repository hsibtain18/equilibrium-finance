"""Proving that a password sign-up owns its email address.

Sign-up takes two steps: a password, then the code sent to the address. Until then the account
can't be used (see `get_current_user`), and it can't be found by other people: otherwise anyone
could sign up with a stranger's address and collect their friend requests.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.user import User
from app.services import mailer
from app.services.auth import AuthError, normalize_email
from app.services.email_codes import CODE_MINUTES, new_code, use_code
from app.services.throttle import assert_allowed

PURPOSE = "verify"


def send_code(db: Session, user: User) -> None:
    if user.email_verified:
        return
    if not mailer.mail_configured():
        raise AuthError("This server can't send email yet. Try again later.", status_code=503)
    assert_allowed(
        "verify-email",
        normalize_email(user.email),
        limit=4,
        window_seconds=900,
        message="Too many requests. Try again in a while.",
    )
    code = new_code(db, user.id, PURPOSE)
    db.commit()
    text, html_body = mailer.render_email(
        "Confirm your email",
        [
            f"Your code is {code}",
            f"Type it into the app within {CODE_MINUTES} minutes. If you didn't sign up for USplit, ignore this email.",
        ],
        plain=True,
    )
    mailer.send_email_background(mailer.Outgoing(user.email, "Your USplit confirmation code", text, html_body))


def verify(db: Session, user: User, code: str) -> User:
    user = db.get(User, user.id) or user  # the signed-in user may come from the request cache
    if user.email_verified:
        return user
    use_code(db, user.id, PURPOSE, code)
    mark_verified(db, user)
    return user


def mark_verified(db: Session, user: User) -> None:
    """The address is theirs: say hello, and hand over the friend requests waiting for it."""
    from app.services.friends import claim_requests_for_new_user  # local imports: avoid a cycle
    from app.services.welcome import send_welcome

    if user.email_verified:
        return
    user.email_verified = True
    db.commit()
    send_welcome(db, user)
    claim_requests_for_new_user(db, user)


def require_verified(user: User) -> None:
    if not user.email_verified:
        raise AuthError("Confirm your email address first. You can do that from Home.", status_code=403)
