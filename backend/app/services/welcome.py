"""The email sent once, when an account is created."""

from sqlalchemy.orm import Session

from app.models.user import User
from app.services import mailer


def send_welcome(db: Session, user: User) -> None:
    if user.welcome_sent or not user.email_verified:
        return
    name = (user.full_name or "there").strip() or "there"
    text, html_body = mailer.render_email(
        f"Welcome to USplit, {name}",
        [
            f"This account is {user.email}.",
            f"Your country is {user.country_name}, so amounts use {user.currency_code}.",
            "Split a bill with friends, keep a shared trip kitty, and see who owes what.",
        ],
        cta_label="Open USplit",
        cta_url=mailer.open_in_app("home"),
    )
    mailer.send_email_background(mailer.Outgoing(user.email, "Your USplit account", text, html_body))
    if mailer.mail_configured():
        user.welcome_sent = True
        db.commit()
