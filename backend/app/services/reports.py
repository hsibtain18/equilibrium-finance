"""Monthly spending report: totals, per-category breakdown and month-over-month change."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.category import Category
from app.models.transaction import Transaction
from app.schemas.reports import CategorySpend, MonthlyReport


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
