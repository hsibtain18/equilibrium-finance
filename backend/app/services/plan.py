"""Free and USplit Plus limits. The server checks them, so no screen or assistant can skip one.

A limit only stops new things being added. Nothing already saved is hidden or removed.
The daily AI allowance is counted separately, in `ai_quota`.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.budget import Budget, SavingsGoal
from app.models.group import ExpenseGroup
from app.models.plan_usage import PlanUsage
from app.models.recurring import RecurringRule
from app.models.user import User
from app.services import config_store
from app.services.auth import AuthError

FREE = "free"
PLUS = "plus"
LIMITS_KEY = "plan.limits_enabled"  # saved by the admin

FREE_LIMITS = {
    "trips": 2,  # active ones the person created
    "recurring": 3,  # active (not paused or finished)
    "budgets": 3,  # category budgets in one month
    "goals": 2,
    "reminders": 5,  # in-app and email, a calendar month
}
FREE_REPORT_MONTHS = 3  # this month and the two before

# The app translates these sentences, so change them there too (core/i18n).
MESSAGES = {
    "trips": "The free plan has {0} active trips or groups at a time. Settle or delete one to add another.",
    "recurring": "The free plan has {0} active repeating payments. Pause or delete one to add another.",
    "budgets": "The free plan has {0} category budgets a month. Remove one to add another.",
    "goals": "The free plan has {0} savings goals. Delete one to add another.",
    "reminders": "You have sent all {0} free reminders this month. WhatsApp messages are still free.",
    "reports": "The free plan shows the last {0} months of reports. Older entries are still in Transactions.",
}


class PlanLimitReached(AuthError):
    """402: the free plan has no room for one more."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=402)


def plan_of(db: Session, user_id: UUID) -> str:
    return db.scalar(select(User.plan).where(User.id == user_id)) or FREE


def saved_switch(db: Session) -> bool | None:
    value = config_store.get_config_value(db, LIMITS_KEY)
    return None if value is None else value.strip().lower() == "true"


def enabled(db: Session) -> bool:
    """Whether the free plan limits are switched on at all."""
    saved = saved_switch(db)
    return settings.plan_limits_enforce if saved is None else saved


def set_enabled(db: Session, on: bool) -> None:
    config_store.upsert_config(db, LIMITS_KEY, "true" if on else "false", False, "Free plan limits on or off")


def limits_apply(db: Session, user_id: UUID) -> bool:
    return enabled(db) and plan_of(db, user_id) != PLUS


def used(db: Session, user_id: UUID, kind: str, *, year: int | None = None, month: int | None = None) -> int:
    today = date.today()
    if kind == "trips":
        query = select(func.count()).select_from(ExpenseGroup).where(
            ExpenseGroup.created_by == user_id, ExpenseGroup.status == "active"
        )
    elif kind == "recurring":
        query = select(func.count()).select_from(RecurringRule).where(
            RecurringRule.user_id == user_id, RecurringRule.is_active.is_(True)
        )
    elif kind == "budgets":
        query = select(func.count()).select_from(Budget).where(
            Budget.user_id == user_id,
            Budget.year == (year or today.year),
            Budget.month == (month or today.month),
        )
    elif kind == "goals":
        query = select(func.count()).select_from(SavingsGoal).where(SavingsGoal.user_id == user_id)
    elif kind == "reminders":
        start = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        query = select(func.count()).select_from(PlanUsage).where(
            PlanUsage.user_id == user_id, PlanUsage.kind == "reminder", PlanUsage.created_at >= start
        )
    else:
        raise ValueError(kind)
    return int(db.scalar(query) or 0)


def refusal(
    db: Session, user_id: UUID, kind: str, *, adding: int = 1, year: int | None = None, month: int | None = None
) -> str | None:
    """Why `adding` more would not fit, or None when it does."""
    if not limits_apply(db, user_id):
        return None
    limit = FREE_LIMITS[kind]
    if used(db, user_id, kind, year=year, month=month) + adding <= limit:
        return None
    return MESSAGES[kind].format(limit)


def check(db: Session, user_id: UUID, kind: str, *, year: int | None = None, month: int | None = None) -> None:
    """Call before adding one. The row lock stops two taps at once both taking the last place."""
    db.execute(select(User.id).where(User.id == user_id).with_for_update())
    message = refusal(db, user_id, kind, year=year, month=month)
    if message:
        raise PlanLimitReached(message)


def earliest_report_day(today: date | None = None) -> date:
    # A day's grace, because the phone may still be in last month when the server is not.
    day = (today or date.today()) - timedelta(days=1)
    months = day.year * 12 + day.month - 1 - (FREE_REPORT_MONTHS - 1)
    return date(months // 12, months % 12 + 1, 1)


def check_report(db: Session, user_id: UUID, since: date) -> None:
    if limits_apply(db, user_id) and since < earliest_report_day():
        raise PlanLimitReached(MESSAGES["reports"].format(FREE_REPORT_MONTHS))
