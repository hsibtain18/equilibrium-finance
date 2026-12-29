"""Outgoing email. Never raises: callers get a status string instead.

Sent through Brevo's HTTPS API when BREVO_API_KEY is set (Render's free plan blocks SMTP), otherwise through SMTP.

Statuses: ``sent`` (SMTP accepted it), ``failed`` (SMTP error), ``not_configured`` (SMTP_HOST empty).
Every message is also appended to an in-memory ``OUTBOX`` so dev/tests can inspect what would be sent.
"""

from __future__ import annotations

import html
import logging
import smtplib
import ssl
import threading
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import parseaddr

import httpx

from app.core.config import settings

logger = logging.getLogger("equilibrium.mailer")

SENT = "sent"
FAILED = "failed"
NOT_CONFIGURED = "not_configured"


@dataclass(frozen=True)
class Outgoing:
    to: str
    subject: str
    text: str
    html: str | None = None


OUTBOX: deque[Outgoing] = deque(maxlen=200)
_OUTBOX_LOCK = threading.Lock()
_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="mailer")


def _clean_header(value: str) -> str:
    return " ".join(value.replace("\r", " ").replace("\n", " ").split())[:200]


def smtp_configured() -> bool:
    return bool(settings.smtp_host.strip())


def mail_configured() -> bool:
    return bool(settings.brevo_api_key.strip()) or smtp_configured()


def _deliver_brevo(msg: Outgoing) -> str:
    name, address = parseaddr(_clean_header(settings.smtp_from))
    body = {
        "sender": {"email": address, "name": name or "USplit"},
        "to": [{"email": _clean_header(msg.to)}],
        "subject": _clean_header(msg.subject),
        "textContent": msg.text,
    }
    if msg.html:
        body["htmlContent"] = msg.html
    try:
        res = httpx.post(
            "https://api.brevo.com/v3/smtp/email",
            json=body,
            headers={"api-key": settings.brevo_api_key.strip()},
            timeout=settings.smtp_timeout_seconds,
        )
        res.raise_for_status()
        return SENT
    except Exception:  # noqa: BLE001 - mail must never break the request
        logger.exception("Email delivery failed: to=%s subject=%s", msg.to, msg.subject)
        return FAILED


def _deliver(msg: Outgoing) -> str:
    if settings.brevo_api_key.strip():
        return _deliver_brevo(msg)
    if not smtp_configured():
        logger.info("Email not sent (email not configured): to=%s subject=%s", msg.to, msg.subject)
        return NOT_CONFIGURED
    email = EmailMessage()
    email["From"] = _clean_header(settings.smtp_from)
    email["To"] = _clean_header(msg.to)
    email["Subject"] = _clean_header(msg.subject)
    email.set_content(msg.text)
    if msg.html:
        email.add_alternative(msg.html, subtype="html")
    try:
        if settings.smtp_use_ssl:
            client: smtplib.SMTP = smtplib.SMTP_SSL(
                settings.smtp_host,
                settings.smtp_port,
                timeout=settings.smtp_timeout_seconds,
                context=ssl.create_default_context(),
            )
        else:
            client = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=settings.smtp_timeout_seconds)
        with client:
            if settings.smtp_starttls and not settings.smtp_use_ssl:
                client.starttls(context=ssl.create_default_context())
            if settings.smtp_user:
                client.login(settings.smtp_user, settings.smtp_password)
            client.send_message(email)
        return SENT
    except Exception:  # noqa: BLE001 - mail must never break the request
        logger.exception("Email delivery failed: to=%s subject=%s", msg.to, msg.subject)
        return FAILED


def send_email(msg: Outgoing) -> str:
    """Send now (blocks up to SMTP_TIMEOUT_SECONDS) and return the delivery status."""
    with _OUTBOX_LOCK:
        OUTBOX.append(msg)
    return _deliver(msg)


def send_email_background(msg: Outgoing) -> None:
    """Fire-and-forget for notification emails where the caller does not need the status."""
    with _OUTBOX_LOCK:
        OUTBOX.append(msg)
    if mail_configured():
        _POOL.submit(_deliver, msg)
    else:
        logger.info("Email not sent (email not configured): to=%s subject=%s", msg.to, msg.subject)


def clear_outbox_for_tests() -> None:
    with _OUTBOX_LOCK:
        OUTBOX.clear()


def render_email(
    heading: str,
    lines: list[str],
    *,
    cta_label: str | None = None,
    cta_url: str | None = None,
    plain: bool = False,
) -> tuple[str, str]:
    """Return (plain_text, html). All user-supplied strings are HTML-escaped.

    ``plain`` drops the heading, colours and button. A message that reads like a person wrote it is
    less likely to be filed as a promotion.
    """
    text_parts = [heading, "", *lines]
    if cta_label and cta_url:
        text_parts += ["", f"{cta_label}: {cta_url}"]
    text_parts += ["", "- USplit"]

    if plain:
        paragraphs = "".join(f"<p>{html.escape(line)}</p>" for line in lines)
        link = ""
        if cta_label and cta_url:
            link = f"<p><a href=\"{html.escape(cta_url, quote=True)}\">{html.escape(cta_label)}</a></p>"
        return "\n".join(text_parts), f"<div>{paragraphs}{link}<p>USplit</p></div>"

    body = "".join(f"<p style=\"margin:0 0 12px\">{html.escape(line)}</p>" for line in lines)
    button = ""
    if cta_label and cta_url:
        button = (
            f"<p style=\"margin:20px 0\"><a href=\"{html.escape(cta_url, quote=True)}\" "
            "style=\"background:#1F6F5C;color:#fff;padding:10px 18px;border-radius:8px;"
            f"text-decoration:none;font-weight:600\">{html.escape(cta_label)}</a></p>"
        )
    page = (
        "<div style=\"font-family:system-ui,sans-serif;max-width:520px;margin:auto;"
        "background:#f6f5f1;color:#1c1b19;padding:24px;border-radius:16px\">"
        f"<h2 style=\"margin:0 0 16px;color:#175244\">{html.escape(heading)}</h2>{body}{button}"
        "<p style=\"color:#5c6560;font-size:12px\">USplit</p></div>"
    )
    return "\n".join(text_parts), page


def app_url(path: str) -> str:
    return settings.app_base_url.rstrip("/") + "/" + path.lstrip("/")


def open_in_app(path: str) -> str:
    """A link the phone opens in the app. /join on the API redirects into the app."""
    base = (settings.api_public_url or settings.app_base_url).rstrip("/")
    return f"{base}/join/{path.lstrip('/')}"
