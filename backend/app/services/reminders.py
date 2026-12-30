"""Reminders for money a friend owes you: a numbered list and a total, sent in the app or copied to WhatsApp.

Only open bills where they owe you are included, oldest first. Amounts are the remaining amounts.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.audit import AppNotification
from app.models.iou import Iou
from app.models.person import Person
from app.models.plan_usage import PlanUsage
from app.models.user import User
from app.schemas.person_ledger import ReminderPreview, ReminderResult
from app.services import mailer, plan
from app.services.auth import AuthError
from app.services.friends import _friend_person, display_name_for
from app.services.person_ledger import _own_person

logger = logging.getLogger("equilibrium.reminders")

COOLDOWN_SECONDS = 24 * 60 * 60
MAX_WHAT = 24

# In-process cooldown, like the login and friend-search limits. Run one worker, or move this to shared storage.
_LOCK = threading.Lock()
_LAST_SENT: dict[tuple[UUID, UUID], float] = {}


@dataclass(frozen=True)
class OpenItem:
    when: date
    what: str
    amount: Decimal


def _num(value: Decimal) -> str:
    return f"{value:,.0f}" if value == value.to_integral_value() else f"{value:,.2f}"


def _grid(items: list[OpenItem]) -> list[str]:
    """Plain-text table that lines up inside a WhatsApp monospace block."""
    rows = [(str(n), f"{i.when:%d %b}", i.what[:MAX_WHAT], _num(i.amount)) for n, i in enumerate(items, 1)]
    head = ("#", "Date", "What", "Amount")
    widths = [max(len(r[c]) for r in [head, *rows]) for c in range(4)]

    def row(r: tuple[str, str, str, str]) -> str:
        return (
            f"{r[0]:>{widths[0]}}  {r[1]:<{widths[1]}}  {r[2]:<{widths[2]}}  {r[3]:>{widths[3]}}"
        )

    rule = "-" * (sum(widths) + 6)
    return [row(head), rule, *[row(r) for r in rows], rule]


def build_preview(who: str, friend_first: str, currency: str, items: list[OpenItem]) -> ReminderPreview:
    total = sum((i.amount for i in items), Decimal("0"))
    count = len(items)
    bills = "bill" if count == 1 else "bills"
    title = f"{who} reminds you: {currency} {_num(total)} open"
    lines = [f"{n}. {i.when:%d %b} · {i.what} · {currency} {_num(i.amount)}" for n, i in enumerate(items, 1)]
    lines.append(f"Total: {currency} {_num(total)} across {count} {bills}")
    grid = _grid(items)
    total_line = f"Total: {currency} {_num(total)}".rjust(len(grid[0]))
    text = "\n".join(
        [
            f"Hi {friend_first}, here's what is still open between us:",
            "",
            "```",
            *grid,
            total_line,
            "```",
            "",
            f"Please settle when you can. Thanks, {who}.",
        ]
    )
    return ReminderPreview(
        count=count, total=total, currency_code=currency, title=title, lines=lines, text=text
    )


def _open_items(db: Session, user: User, person: Person) -> list[OpenItem]:
    ious = db.scalars(
        select(Iou)
        .where(
            Iou.owner_user_id == user.id,
            Iou.person_id == person.id,
            Iou.direction == "they_owe",
            Iou.status == "open",
        )
        .order_by(Iou.created_at.asc())
    ).all()
    return [
        OpenItem(
            when=i.created_at.date(),
            what=i.note or ("Shared expense" if i.transaction_id else "IOU"),
            amount=Decimal(i.remaining_amount),
        )
        for i in ious
        if Decimal(i.remaining_amount) > 0
    ]


def _friend_first_name(person: Person) -> str:
    parts = person.display_name.split()
    return parts[0] if parts else "there"


def reminder_preview(db: Session, user: User, person_id: UUID) -> ReminderPreview:
    person = _own_person(db, user.id, person_id)
    items = _open_items(db, user, person)
    if not items:
        raise AuthError("Nothing is open for them to pay.", status_code=400)
    return build_preview(
        display_name_for(db, user), _friend_first_name(person), user.currency_code, items
    )


def claim_cooldown(key: tuple[UUID, UUID], now: float | None = None) -> bool:
    """True if this sender may remind this friend now. Claiming starts the 24-hour window."""
    now = time.monotonic() if now is None else now
    with _LOCK:
        last = _LAST_SENT.get(key)
        if last is not None and now - last < COOLDOWN_SECONDS:
            return False
        _LAST_SENT[key] = now
        return True


def release_cooldown(key: tuple[UUID, UUID]) -> None:
    with _LOCK:
        _LAST_SENT.pop(key, None)


def reset_reminder_cooldowns_for_tests() -> None:
    with _LOCK:
        _LAST_SENT.clear()


def remind_person(db: Session, user: User, person_id: UUID) -> ReminderResult:
    """Put the reminder in the friend's notifications and email it. Only for friends on the app."""
    person = _own_person(db, user.id, person_id)
    if person.linked_user_id is None:
        raise AuthError("This friend is not on the app. Send a WhatsApp reminder instead.", status_code=400)
    other = db.get(User, person.linked_user_id)
    if other is None or not other.is_active:
        raise AuthError("This friend's account is not active.", status_code=400)

    items = _open_items(db, user, person)
    if not items:
        raise AuthError("Nothing is open for them to pay.", status_code=400)

    plan.check(db, user.id, "reminders")
    key = (user.id, person.id)
    if not claim_cooldown(key):
        raise AuthError("You already sent this friend a reminder in the last 24 hours.", status_code=429)

    preview = build_preview(display_name_for(db, user), _friend_first_name(person), user.currency_code, items)
    try:
        db.add(
            AppNotification(
                user_id=other.id,
                title=preview.title,
                body="\n".join(preview.lines),
                kind="reminder",
            )
        )
        db.add(PlanUsage(user_id=user.id, kind="reminder"))
        db.commit()
    except Exception:
        db.rollback()
        release_cooldown(key)
        raise

    try:
        mine = _friend_person(db, other.id, user)
        text, html_body = mailer.render_email(
            preview.title,
            preview.lines,
            cta_label="Open your friends",
            cta_url=mailer.app_url(f"/friends/{mine.id}" if mine else "/friends"),
        )
        mailer.send_email_background(mailer.Outgoing(other.email, preview.title, text, html_body))
    except Exception:  # noqa: BLE001 - the in-app reminder is already saved
        logger.exception("Could not email a reminder")

    return ReminderResult(
        sent=True,
        count=preview.count,
        total=preview.total,
        currency_code=preview.currency_code,
        title=preview.title,
        lines=preview.lines,
    )
