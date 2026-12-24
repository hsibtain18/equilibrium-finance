"""Posts recurring payments without anyone opening the app, and warns about tomorrow's.

Runs inside the API process (there is one worker), at start-up and then hourly. A sleeping free
host runs nothing; it catches up as soon as it wakes.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.audit import AppNotification
from app.models.recurring import RecurringRule
from app.models.user import User
from app.services.auth import AuthError
from app.services.recurring import run_due_recurring

logger = logging.getLogger("equilibrium.scheduler")

INTERVAL_SECONDS = 3600


def _label(rule: RecurringRule) -> str:
    return rule.merchant or rule.note or ("Payment" if rule.txn_type == "expense" else "Income")


def _money(value: Decimal, currency: str) -> str:
    value = Decimal(value)
    return f"{currency} {value:,.0f}" if value == value.to_integral_value() else f"{currency} {value:,.2f}"


def remind_due_tomorrow(db: Session, today: date) -> int:
    """One notification per rule per due date."""
    tomorrow = today + timedelta(days=1)
    rules = db.scalars(
        select(RecurringRule).where(
            RecurringRule.is_active.is_(True),
            RecurringRule.next_run_on == tomorrow,
            (RecurringRule.end_on.is_(None)) | (RecurringRule.end_on >= tomorrow),
        )
    ).all()
    added = 0
    for rule in rules:
        title = f"{_label(rule)} is due tomorrow"[:160]
        body = f"{_money(rule.amount, rule.currency_code)} on {tomorrow.isoformat()}."
        exists = db.scalar(
            select(AppNotification.id).where(
                AppNotification.user_id == rule.user_id,
                AppNotification.kind == "bill",
                AppNotification.title == title,
                AppNotification.body == body,
            )
        )
        if exists is None:
            db.add(AppNotification(user_id=rule.user_id, title=title, body=body, kind="bill"))
            added += 1
    db.commit()
    return added


def run_once(db: Session, today: date | None = None) -> int:
    """Post everything due for everyone. Returns how many entries were created."""
    today = today or date.today()
    user_ids = db.scalars(
        select(RecurringRule.user_id)
        .where(RecurringRule.is_active.is_(True), RecurringRule.next_run_on <= today)
        .distinct()
    ).all()
    created = 0
    for user_id in user_ids:
        user = db.get(User, user_id)
        if user is None or not user.is_active:
            continue
        try:
            result = run_due_recurring(db, user, as_of=today)
            created += result.created
            if result.created:
                many = result.created != 1
                db.add(
                    AppNotification(
                        user_id=user_id,
                        title=f"{result.created} recurring {'entries' if many else 'entry'} recorded",
                        body="Added to your transactions on schedule.",
                        kind="bill",
                    )
                )
                db.commit()
        except AuthError:  # e.g. this person is still looking at sample data
            db.rollback()
        except Exception:  # noqa: BLE001 - one person's bad rule must not stop the others
            db.rollback()
            logger.exception("Recurring run failed for user %s", user_id)
    remind_due_tomorrow(db, today)
    return created


def _tick() -> None:
    with SessionLocal() as db:
        run_once(db)


async def run_forever() -> None:
    while True:
        try:
            await asyncio.to_thread(_tick)
        except Exception:  # noqa: BLE001 - keep ticking
            logger.exception("Scheduled run failed")
        await asyncio.sleep(INTERVAL_SECONDS)
