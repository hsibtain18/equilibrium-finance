"""Defaults for the quick-add sheet, taken from the user's most recent expenses."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.transaction import Transaction
from app.schemas.assist import QuickDefaultsPublic

RECENT_WINDOW = 40
RECENT_CATEGORY_LIMIT = 6


def quick_defaults(db: Session, user_id: UUID) -> QuickDefaultsPublic:
    rows = db.execute(
        select(Transaction.account_id, Transaction.category_id)
        .join(Account, Account.id == Transaction.account_id)
        .where(Transaction.user_id == user_id, Transaction.txn_type == "expense")
        .order_by(Transaction.created_at.desc())
        .limit(RECENT_WINDOW)
    ).all()
    if not rows:
        return QuickDefaultsPublic()

    recent: list[UUID] = []
    for _, category_id in rows:
        if category_id and category_id not in recent:
            recent.append(category_id)
        if len(recent) >= RECENT_CATEGORY_LIMIT:
            break

    account_id, category_id = rows[0]
    return QuickDefaultsPublic(
        account_id=account_id,
        category_id=category_id,
        recent_category_ids=recent,
    )
