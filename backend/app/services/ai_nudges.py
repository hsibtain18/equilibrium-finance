"""Rule-based nudges for the home screen. No LLM: every message is derived from ledger rows."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.iou import Iou
from app.models.person import Person
from app.models.recurring import RecurringRule
from app.models.transaction import Transaction
from app.core.countries import display_money, set_display_currency
from app.schemas.ai import NudgePublic
from app.services.profile import user_currency

STALE_IOU_DAYS = 14
QUIET_DAYS = 3
PACE_RATIO = Decimal("1.2")
PACE_MIN_DELTA = Decimal("1000")
MAX_NUDGES = 6

_SEVERITY_ORDER = {"critical": 0, "warn": 1, "info": 2}


def _fmt(amount: Decimal) -> str:
    return display_money(amount)


def _budget_nudges(db: Session, user_id: UUID, today: date) -> list[NudgePublic]:
    from app.services.v1_features import list_budgets

    out: list[NudgePublic] = []
    for b in list_budgets(db, user_id, today.year, today.month):
        name = b.category_name or "Budget"
        if b.progress_pct >= 100:
            over = Decimal(b.spent_amount) - Decimal(b.limit_amount)
            out.append(NudgePublic(
                id=f"budget-over-{b.id}", kind="budget", severity="critical",
                title=f"{name} budget exceeded",
                body=f"Spent {_fmt(Decimal(b.spent_amount))} of {_fmt(Decimal(b.limit_amount))} ({_fmt(over)} over).",
                action_url="/budgets",
            ))
        elif b.progress_pct >= 80:
            left = Decimal(b.limit_amount) - Decimal(b.spent_amount)
            out.append(NudgePublic(
                id=f"budget-near-{b.id}", kind="budget", severity="warn",
                title=f"{name} budget at {b.progress_pct:.0f}%",
                body=f"{_fmt(left)} left for the rest of the month.",
                action_url="/budgets",
            ))
    return out


def _recurring_nudges(db: Session, user_id: UUID, today: date) -> list[NudgePublic]:
    rules = db.scalars(
        select(RecurringRule).where(
            RecurringRule.user_id == user_id,
            RecurringRule.is_active.is_(True),
            RecurringRule.next_run_on >= today,
            RecurringRule.next_run_on <= today + timedelta(days=3),
        ).order_by(RecurringRule.next_run_on)
    ).all()
    out: list[NudgePublic] = []
    for rule in rules:
        days = (rule.next_run_on - today).days
        when = "today" if days == 0 else "tomorrow" if days == 1 else f"in {days} days"
        label = rule.merchant or rule.note or ("Income" if rule.txn_type == "income" else "Bill")
        out.append(NudgePublic(
            id=f"recurring-{rule.id}-{rule.next_run_on.isoformat()}", kind="recurring", severity="info",
            title=f"{label} due {when}",
            body=f"{_fmt(Decimal(rule.amount))} {rule.txn_type} scheduled for {rule.next_run_on:%a %d %b}.",
            action_url="/recurring",
        ))
    return out


def _iou_nudges(db: Session, user_id: UUID, now: datetime) -> list[NudgePublic]:
    cutoff = now - timedelta(days=STALE_IOU_DAYS)
    rows = db.execute(
        select(Person.id, Person.display_name, func.sum(Iou.remaining_amount), func.min(Iou.created_at))
        .join(Person, Person.id == Iou.person_id)
        .where(
            Iou.owner_user_id == user_id,
            Iou.direction == "they_owe",
            Iou.status == "open",
            Iou.remaining_amount > 0,
            Iou.created_at <= cutoff,
        )
        .group_by(Person.id, Person.display_name)
        .order_by(func.sum(Iou.remaining_amount).desc())
        .limit(3)
    ).all()
    out: list[NudgePublic] = []
    for person_id, name, total, oldest in rows:
        age = max((now - oldest).days, STALE_IOU_DAYS) if oldest else STALE_IOU_DAYS
        out.append(NudgePublic(
            id=f"iou-{person_id}", kind="iou", severity="info",
            title=f"{name} owes you {_fmt(Decimal(total))}",
            body=f"Open for {age} days. A friendly reminder might help.",
            action_url="/friends",
        ))
    return out


def _spend_between(db: Session, user_id: UUID, start: date, end_inclusive: date) -> Decimal:
    total = db.scalar(
        select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            Transaction.user_id == user_id,
            Transaction.txn_type == "expense",
            Transaction.occurred_on >= start,
            Transaction.occurred_on <= end_inclusive,
        )
    )
    return Decimal(total or 0)


def _pace_nudge(db: Session, user_id: UUID, today: date) -> list[NudgePublic]:
    month_start = today.replace(day=1)
    prev_end_of_month = month_start - timedelta(days=1)
    prev_start = prev_end_of_month.replace(day=1)
    prev_same_day = prev_start.replace(day=min(today.day, prev_end_of_month.day))
    current = _spend_between(db, user_id, month_start, today)
    previous = _spend_between(db, user_id, prev_start, prev_same_day)
    if previous <= 0 or current < previous * PACE_RATIO or current - previous < PACE_MIN_DELTA:
        return []
    pct = (current / previous - 1) * 100
    return [NudgePublic(
        id=f"pace-{today:%Y-%m}", kind="pace", severity="warn",
        title=f"Spending {pct:.0f}% faster than last month",
        body=f"{_fmt(current)} so far vs {_fmt(previous)} by day {today.day} last month.",
        action_url="/transactions",
    )]


def _quiet_nudge(db: Session, user_id: UUID, today: date) -> list[NudgePublic]:
    last = db.scalar(select(func.max(Transaction.occurred_on)).where(Transaction.user_id == user_id))
    if last is None:
        return []
    gap = (today - last).days
    if gap < QUIET_DAYS:
        return []
    return [NudgePublic(
        id=f"quiet-{today.isoformat()}", kind="quiet", severity="info",
        title=f"Nothing logged for {gap} days",
        body="Type what you spent in plain words and AI will draft it for you.",
        action_url="/expenses/ai",
    )]


def _friend_request_nudge(db: Session, user_id: UUID) -> list[NudgePublic]:
    from app.models.user import User
    from app.services.friends import pending_incoming_count

    user = db.get(User, user_id)
    count = pending_incoming_count(db, user_id, user.email) if user else 0
    if not count:
        return []
    return [NudgePublic(
        id=f"friend-requests-{count}", kind="friend", severity="warn",
        title=f"{count} friend request{'s' if count != 1 else ''} waiting",
        body="Accept to split expenses and keep IOUs in sync.",
        action_url="/friends/add?tab=requests",
    )]


def build_nudges(db: Session, user_id: UUID, today: date | None = None, now: datetime | None = None) -> list[NudgePublic]:
    base = today or date.today()
    moment = now or datetime.now(timezone.utc)
    set_display_currency(user_currency(db, user_id))
    nudges = (
        _friend_request_nudge(db, user_id)
        + _budget_nudges(db, user_id, base)
        + _pace_nudge(db, user_id, base)
        + _recurring_nudges(db, user_id, base)
        + _iou_nudges(db, user_id, moment)
        + _quiet_nudge(db, user_id, base)
    )
    nudges.sort(key=lambda n: _SEVERITY_ORDER.get(n.severity, 9))
    return nudges[:MAX_NUDGES]
