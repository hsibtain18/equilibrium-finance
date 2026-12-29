"""Find, total and export transactions."""

from __future__ import annotations

import csv
import io
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import Select, case, func, or_, select
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.category import Category
from app.models.transaction import Transaction
from app.schemas.ledger import TransactionPublic
from app.schemas.v1_extra import TransactionTotals
from app.services.shared_view import attach_split_people


def _filtered(
    stmt: Select,
    user_id: UUID,
    *,
    q: str | None = None,
    txn_type: str | None = None,
    account_id: UUID | None = None,
    category_id: UUID | None = None,
    tag: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    min_amount: Decimal | None = None,
    max_amount: Decimal | None = None,
) -> Select:
    """Narrow a query over transactions to the person's own rows that match the filters."""
    stmt = (
        stmt.join(Account, Account.id == Transaction.account_id)
        .outerjoin(Category, Category.id == Transaction.category_id)
        .where(Transaction.user_id == user_id)
    )
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Transaction.note.ilike(like),
                Transaction.merchant.ilike(like),
                Transaction.tags.ilike(like),
                Category.name.ilike(like),
            )
        )
    if min_amount is not None:
        stmt = stmt.where(Transaction.amount >= min_amount)
    if max_amount is not None:
        stmt = stmt.where(Transaction.amount <= max_amount)
    if txn_type:
        stmt = stmt.where(Transaction.txn_type == txn_type)
    if account_id:
        stmt = stmt.where(Transaction.account_id == account_id)
    if category_id:
        stmt = stmt.where(Transaction.category_id == category_id)
    if tag:
        stmt = stmt.where(Transaction.tags.ilike(f"%{tag.strip()}%"))
    if date_from:
        stmt = stmt.where(Transaction.occurred_on >= date_from)
    if date_to:
        stmt = stmt.where(Transaction.occurred_on <= date_to)
    return stmt


def summarize_transactions(db: Session, user_id: UUID, **filters: Any) -> TransactionTotals:
    """Count and net flow over every match, however many of them the app has loaded."""
    signed = case(
        (Transaction.txn_type == "income", Transaction.amount),
        (Transaction.txn_type == "expense", -Transaction.amount),
        else_=0,
    )
    stmt = select(func.count(Transaction.id), func.coalesce(func.sum(signed), 0)).select_from(Transaction)
    count, net = db.execute(_filtered(stmt, user_id, **filters)).one()
    return TransactionTotals(count=count, net=net)


def search_transactions(
    db: Session, user_id: UUID, *, limit: int = 50, offset: int = 0, **filters: Any
) -> list[TransactionPublic]:
    # The id settles ties, so pages never repeat or skip a row.
    rows = db.execute(
        _filtered(select(Transaction, Account.name, Category.name).select_from(Transaction), user_id, **filters)
        .order_by(Transaction.occurred_on.desc(), Transaction.created_at.desc(), Transaction.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    items: list[TransactionPublic] = []
    for txn, account_name, category_name in rows:
        item = TransactionPublic.model_validate(txn)
        item.account_name = account_name
        item.category_name = category_name
        items.append(item)
    attach_split_people(db, user_id, items)
    return items


def export_transactions_csv(db: Session, user_id: UUID) -> str:
    rows = search_transactions(db, user_id, limit=1000)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        ["id", "date", "type", "amount", "currency", "account", "category", "merchant", "note", "tags"]
    )
    for t in rows:
        writer.writerow(
            [
                str(t.id),
                t.occurred_on.isoformat(),
                t.txn_type,
                str(t.amount),
                t.currency_code,
                t.account_name or "",
                t.category_name or "",
                t.merchant or "",
                t.note or "",
                getattr(t, "tags", None) or "",
            ]
        )
    return buf.getvalue()
