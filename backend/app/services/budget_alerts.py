"""Notify the user once when an expense takes a category budget past 80% or 100%."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.audit import AppNotification
from app.models.budget import Budget
from app.models.category import Category

WARN_PCT = 80
OVER_PCT = 100


def check_budget_alert(db: Session, user_id: UUID, category_id: UUID | None, occurred_on: date) -> None:
    """Add a notification (once per budget, month and level). Runs inside the caller's transaction."""
    if category_id is None:
        return
    budget = db.scalar(
        select(Budget).where(
            Budget.user_id == user_id,
            Budget.category_id == category_id,
            Budget.year == occurred_on.year,
            Budget.month == occurred_on.month,
        )
    )
    if budget is None or Decimal(budget.limit_amount) <= 0:
        return

    from app.services.budgets import category_spend  # local import: budgets imports this module's callers

    spent = category_spend(db, user_id, category_id, occurred_on.year, occurred_on.month)
    limit = Decimal(budget.limit_amount)
    pct = float(spent / limit * 100)
    level = OVER_PCT if pct >= OVER_PCT else WARN_PCT if pct >= WARN_PCT else 0
    if not level:
        return

    name = db.scalar(select(Category.name).where(Category.id == category_id)) or "Budget"
    period = f"{occurred_on.year}-{occurred_on.month:02d}"
    title = f"{name} budget {'exceeded' if level == OVER_PCT else 'at 80%'} ({period})"
    already = db.scalar(
        select(AppNotification.id).where(
            AppNotification.user_id == user_id,
            AppNotification.kind == "budget",
            AppNotification.title == title,
        )
    )
    if already is not None:
        return

    code = budget.currency_code
    body = f"You have spent {spent:,.0f} of {limit:,.0f} {code} on {name} this month ({pct:.0f}%)."
    db.add(AppNotification(user_id=user_id, title=title, body=body, kind="budget"))
