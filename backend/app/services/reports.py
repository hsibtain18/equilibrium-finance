"""Monthly spending report: totals, per-category breakdown and month-over-month change."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.category import Category
from app.models.transaction import Transaction
from app.schemas.reports import CategorySpend, MonthlyReport, MonthTotal, RangeCategory, RangeReport


def _bounds(year: int, month: int) -> tuple[date, date]:
    start = date(year, month, 1)
    end = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return start, end


def _prev(year: int, month: int) -> tuple[int, int]:
    return (year - 1, 12) if month == 1 else (year, month - 1)


def _totals(db: Session, user_id: UUID, start: date, end: date) -> dict[str, Decimal]:
    rows = db.execute(
        select(Transaction.txn_type, func.coalesce(func.sum(Transaction.amount), 0))
        .where(
            Transaction.user_id == user_id,
            Transaction.occurred_on >= start,
            Transaction.occurred_on < end,
            Transaction.txn_type.in_(("expense", "income")),
        )
        .group_by(Transaction.txn_type)
    ).all()
    out = {"expense": Decimal(0), "income": Decimal(0)}
    for kind, total in rows:
        out[kind] = Decimal(total or 0)
    return out


def _by_category(db: Session, user_id: UUID, start: date, end: date) -> dict[UUID | None, Decimal]:
    rows = db.execute(
        select(Transaction.category_id, func.coalesce(func.sum(Transaction.amount), 0))
        .where(
            Transaction.user_id == user_id,
            Transaction.txn_type == "expense",
            Transaction.occurred_on >= start,
            Transaction.occurred_on < end,
        )
        .group_by(Transaction.category_id)
    ).all()
    return {cid: Decimal(total or 0) for cid, total in rows}


def monthly_report(db: Session, user_id: UUID, year: int, month: int, currency: str) -> MonthlyReport:
    start, end = _bounds(year, month)
    py, pm = _prev(year, month)
    pstart, pend = _bounds(py, pm)

    totals = _totals(db, user_id, start, end)
    prev_totals = _totals(db, user_id, pstart, pend)
    now = _by_category(db, user_id, start, end)
    before = _by_category(db, user_id, pstart, pend)

    names = {
        c.id: c.name
        for c in db.scalars(select(Category).where(Category.user_id == user_id)).all()
    }
    spent = totals["expense"]
    items: list[CategorySpend] = []
    for cid in set(now) | set(before):
        amount = now.get(cid, Decimal(0))
        prev = before.get(cid, Decimal(0))
        items.append(
            CategorySpend(
                category_id=cid,
                name=names.get(cid, "Uncategorised"),
                amount=amount,
                previous_amount=prev,
                share_pct=float(amount / spent * 100) if spent > 0 else 0.0,
            )
        )
    items.sort(key=lambda i: i.amount, reverse=True)

    prev_spent = prev_totals["expense"]
    change = float((spent - prev_spent) / prev_spent * 100) if prev_spent > 0 else None
    return MonthlyReport(
        year=year,
        month=month,
        currency_code=currency,
        spent=spent,
        income=totals["income"],
        net=totals["income"] - spent,
        previous_spent=prev_spent,
        change_pct=change,
        categories=items,
    )


def range_report(db: Session, user_id: UUID, date_from: date, date_to: date, currency: str) -> RangeReport:
    """Totals for any span of days (both ends included), month by month and by category."""
    end = date_to + timedelta(days=1)
    totals = _totals(db, user_id, date_from, end)

    months: dict[str, dict[str, Decimal]] = {}
    year, month = date_from.year, date_from.month
    while (year, month) <= (date_to.year, date_to.month):
        months[f"{year:04d}-{month:02d}"] = {"expense": Decimal(0), "income": Decimal(0)}
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    # Grouped by day here and by month below, so the same query works on every database.
    rows = db.execute(
        select(Transaction.occurred_on, Transaction.txn_type, func.sum(Transaction.amount))
        .where(
            Transaction.user_id == user_id,
            Transaction.occurred_on >= date_from,
            Transaction.occurred_on < end,
            Transaction.txn_type.in_(("expense", "income")),
        )
        .group_by(Transaction.occurred_on, Transaction.txn_type)
    ).all()
    for day, kind, total in rows:
        months[f"{day.year:04d}-{day.month:02d}"][kind] += Decimal(total or 0)

    names = {c.id: c.name for c in db.scalars(select(Category).where(Category.user_id == user_id)).all()}
    spent = totals["expense"]
    categories = [
        RangeCategory(
            category_id=cid,
            name=names.get(cid, "Uncategorised"),
            amount=amount,
            share_pct=float(amount / spent * 100) if spent > 0 else 0.0,
        )
        for cid, amount in _by_category(db, user_id, date_from, end).items()
    ]
    categories.sort(key=lambda c: c.amount, reverse=True)
    return RangeReport(
        date_from=date_from,
        date_to=date_to,
        currency_code=currency,
        spent=spent,
        income=totals["income"],
        net=totals["income"] - spent,
        months=[MonthTotal(month=k, spent=m["expense"], income=m["income"]) for k, m in months.items()],
        categories=categories,
    )
