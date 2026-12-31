"""Phone notifications through Firebase Cloud Messaging (HTTP v1).

Sent for three things only: a friend request, an expense added to a group, and an expense split with
you. Nothing leaves the server until FIREBASE_SERVICE_ACCOUNT_JSON is set, and a failed send never
affects the request that caused it.
"""

from __future__ import annotations

import base64
import json
import logging
import threading
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from uuid import UUID

import httpx
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import service_account
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.settings import PushSubscription

logger = logging.getLogger("equilibrium.push")

SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
# The app creates this Android channel; keep the two names in step.
CHANNEL_ID = "usplit_updates"
# A person's phones and tablets. Registering one more forgets the oldest.
MAX_DEVICES = 5
LANGUAGES = ("en", "ur", "ar")

_TEXT = {
    "en": {
        "friend_title": "New friend request",
        "friend_body": "{name} wants to connect with you on USplit.",
        "group_title": "{name} added an expense in {group}",
        "split_title": "{name} split an expense with you",
        "share": "Your share: {share}",
    },
    "ur": {
        "friend_title": "دوستی کی نئی درخواست",
        "friend_body": "{name} USplit پر آپ سے جڑنا چاہتے ہیں۔",
        "group_title": "{name} نے {group} میں خرچ شامل کیا",
        "split_title": "{name} نے آپ کے ساتھ ایک خرچ تقسیم کیا",
        "share": "آپ کا حصہ: {share}",
    },
    "ar": {
        "friend_title": "طلب صداقة جديد",
        "friend_body": "يريد {name} التواصل معك على USplit.",
        "group_title": "أضاف {name} مصروفًا في {group}",
        "split_title": "قسّم {name} مصروفًا معك",
        "share": "حصتك: {share}",
    },
}


@dataclass(frozen=True)
class Message:
    title: str
    body: str


@dataclass(frozen=True)
class Outgoing:
    token: str
    title: str
    body: str
    route: str


OUTBOX: deque[Outgoing] = deque(maxlen=200)
_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="push")
_LOCK = threading.Lock()
_credentials: tuple[str, service_account.Credentials] | None = None


def friend_request(name: str) -> dict[str, Message]:
    return {
        lang: Message(words["friend_title"], words["friend_body"].format(name=name))
        for lang, words in _TEXT.items()
    }


def shared_expense(
    name: str, label: str, amount: str, *, group: str | None = None, share: str | None = None
) -> dict[str, Message]:
    out: dict[str, Message] = {}
    for lang, words in _TEXT.items():
        title = (words["group_title"] if group else words["split_title"]).format(name=name, group=group)
        body = f"{label} · {amount}"
        if share is not None:
            body += "\n" + words["share"].format(share=share)
        out[lang] = Message(title, body)
    return out


def _service_account() -> dict | None:
    """The key from the environment, as JSON or base64-encoded JSON."""
    raw = settings.firebase_service_account_json.strip()
    if not raw:
        return None
    try:
        if not raw.startswith("{"):
            raw = base64.b64decode(raw, validate=True).decode()
        info = json.loads(raw)
        if not {"project_id", "client_email", "private_key"} <= set(info):
            raise ValueError("not a service account key")
    except ValueError:
        # Never log the value itself: it holds a private key.
        logger.error("FIREBASE_SERVICE_ACCOUNT_JSON is not a service account key; phone alerts are off")
        return None
    return info


def push_configured() -> bool:
    return _service_account() is not None


def _access_token(info: dict) -> str:
    global _credentials
    with _LOCK:
        if _credentials is None or _credentials[0] != info["private_key"]:
            creds = service_account.Credentials.from_service_account_info(info, scopes=[SCOPE])
            _credentials = (info["private_key"], creds)
        creds = _credentials[1]
        if not creds.valid:
            creds.refresh(GoogleRequest())
        return creds.token


def _is_gone(response: httpx.Response) -> bool:
    """True when Firebase says this phone's token will never work again (app removed, data cleared)."""
    if response.status_code != 404:
        return False
    try:
        details = response.json()["error"].get("details", [])
    except (ValueError, KeyError, AttributeError):
        return False
    return any(d.get("errorCode") == "UNREGISTERED" for d in details)


def _forget_token(token: str) -> None:
    with SessionLocal() as db:
        db.execute(delete(PushSubscription).where(PushSubscription.endpoint == token))
        db.commit()


def _deliver(msg: Outgoing) -> None:
    try:
        info = _service_account()
        if info is None:
            return
        response = httpx.post(
            f"https://fcm.googleapis.com/v1/projects/{info['project_id']}/messages:send",
            headers={"Authorization": f"Bearer {_access_token(info)}"},
            json={
                "message": {
                    "token": msg.token,
                    "notification": {"title": msg.title, "body": msg.body},
                    "data": {"route": msg.route},
                    "android": {"priority": "high", "notification": {"channel_id": CHANNEL_ID}},
                }
            },
            timeout=10.0,
        )
        if _is_gone(response):
            _forget_token(msg.token)
        elif response.status_code >= 400:
            logger.warning("Phone alert refused by Firebase: HTTP %s", response.status_code)
    except Exception:  # noqa: BLE001 - alerts are best-effort
        logger.exception("Phone alert could not be sent")


def _lang(row: PushSubscription) -> str | None:
    """The phone's language, or None for a row that is not a Firebase token."""
    try:
        meta = json.loads(row.keys_json or "")
        if meta.get("kind") != "fcm":
            return None
    except (ValueError, AttributeError):
        return None
    return meta.get("lang") if meta.get("lang") in LANGUAGES else "en"


def notify_phone(db: Session, user_id: UUID, messages: dict[str, Message], route: str) -> int:
    """Queue an alert to every phone this person is signed in on. Call after the change is committed."""
    try:
        rows = db.scalars(
            select(PushSubscription).where(
                PushSubscription.user_id == user_id, PushSubscription.enabled.is_(True)
            )
        ).all()
        queued = 0
        for row in rows:
            lang = _lang(row)
            if lang is None:
                continue
            msg = Outgoing(row.endpoint, messages[lang].title, messages[lang].body, route)
            OUTBOX.append(msg)
            if push_configured():
                _POOL.submit(_deliver, msg)
            queued += 1
        return queued
    except Exception:  # noqa: BLE001 - the change is already saved
        logger.exception("Could not queue a phone alert")
        return 0


def register_device(db: Session, user_id: UUID, token: str, *, lang: str = "en") -> None:
    """Remember this phone for this person. A phone only ever belongs to whoever signed in last."""
    db.execute(
        delete(PushSubscription).where(PushSubscription.endpoint == token, PushSubscription.user_id != user_id)
    )
    meta = json.dumps({"kind": "fcm", "lang": lang if lang in LANGUAGES else "en"})
    existing = db.scalar(
        select(PushSubscription).where(PushSubscription.user_id == user_id, PushSubscription.endpoint == token)
    )
    if existing:
        existing.enabled = True
        existing.keys_json = meta
    else:
        older = db.scalars(
            select(PushSubscription)
            .where(PushSubscription.user_id == user_id)
            .order_by(PushSubscription.created_at.desc())
            .offset(MAX_DEVICES - 1)
        ).all()
        for row in older:
            db.delete(row)
        db.add(PushSubscription(user_id=user_id, endpoint=token, keys_json=meta, enabled=True))
    db.commit()


def unregister_device(db: Session, user_id: UUID, token: str) -> None:
    db.execute(
        delete(PushSubscription).where(PushSubscription.user_id == user_id, PushSubscription.endpoint == token)
    )
    db.commit()
