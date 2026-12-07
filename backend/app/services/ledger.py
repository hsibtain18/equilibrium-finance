from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.category import Category
from app.models.transaction import Transaction
from app.schemas.ledger import AccountPublic, HomeSummary, TransactionPublic

ASSET_TYPES = {"cash", "bank", "wallet"}


def list_accounts(db: Session, user_id: UUID) -> list[Account]:
    return list(
        db.scalars(
            select(Account).where(Account.user_id == user_id).order_by(Account.name.asc())
        ).all()
    )


def list_recent_transactions(db: Session, user_id: UUID, *, limit: int = 8) -> list[TransactionPublic]:
    rows = db.execute(
        select(Transaction, Account.name, Category.name)
        .join(Account, Account.id == Transaction.account_id)
        .outerjoin(Category, Category.id == Transaction.category_id)
        .where(Transaction.user_id == user_id)
        .order_by(Transaction.occurred_on.desc(), Transaction.created_at.desc())
        .limit(limit)
    ).all()

    items: list[TransactionPublic] = []
    for txn, account_name, category_name in rows:
        item = TransactionPublic.model_validate(txn)
        item.account_name = account_name
        item.category_name = category_name
        items.append(item)
    return items


def home_summary(db: Session, user_id: UUID) -> HomeSummary:
    accounts = list_accounts(db, user_id)
    spendable = sum(
        (a.balance for a in accounts if a.account_type in ASSET_TYPES),
        Decimal("0.00"),
    )
    return HomeSummary(
        spendable_today=spendable,
        currency_code="PKR",
        accounts=[AccountPublic.model_validate(a) for a in accounts],
        recent_transactions=list_recent_transactions(db, user_id),
    )
