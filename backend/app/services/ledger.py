from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.category import Category
from app.models.iou import Iou
from app.models.transaction import Transaction
from app.schemas.ledger import (
    AccountCreate,
    AccountPublic,
    CategoryCreate,
    ExpenseCreate,
    HomeSummary,
    TransactionCreate,
    TransactionPublic,
)
from app.services.auth import AuthError
from app.services.budget_alerts import check_budget_alert
from app.services.profile import require_profile_currency, user_currency

ASSET_TYPES = {"cash", "bank", "wallet"}


def list_accounts(db: Session, user_id: UUID) -> list[Account]:
    return list(
        db.scalars(
            select(Account).where(Account.user_id == user_id).order_by(Account.name.asc())
        ).all()
    )


def create_account(db: Session, user_id: UUID, payload: AccountCreate) -> Account:
    existing = db.scalar(
        select(Account).where(Account.user_id == user_id, Account.name == payload.name)
    )
    if existing is not None:
        raise AuthError("An account with this name already exists", status_code=409)

    account = Account(
        user_id=user_id,
        name=payload.name,
        account_type=payload.account_type,
        currency_code=require_profile_currency(db, user_id, payload.currency_code),
        balance=payload.opening_balance,
    )
    db.add(account)
    db.commit()
    db.refresh(account)
    return account


def already_saved(db: Session, user_id: UUID, client_key: str | None) -> Transaction | None:
    """The entry an earlier send of this same request created, if it got through."""
    if not client_key:
        return None
    return db.scalar(
        select(Transaction).where(Transaction.user_id == user_id, Transaction.client_key == client_key)
    )


def create_expense(db: Session, user_id: UUID, payload: ExpenseCreate) -> Transaction:
    return create_transaction(
        db,
        user_id,
        TransactionCreate(
            txn_type="expense",
            client_key=payload.client_key,
            account_id=payload.account_id,
            category_id=payload.category_id,
            amount=payload.amount,
            occurred_on=payload.occurred_on,
            note=payload.note,
            merchant=payload.merchant,
        ),
    )


def create_transaction(db: Session, user_id: UUID, payload: TransactionCreate) -> Transaction:
    if saved := already_saved(db, user_id, payload.client_key):
        return saved
    account = db.scalar(
        select(Account).where(Account.id == payload.account_id, Account.user_id == user_id)
    )
    if account is None:
        raise AuthError("Account not found", status_code=404)

    if payload.category_id is not None:
        category = db.scalar(
            select(Category).where(
                Category.id == payload.category_id,
                Category.user_id == user_id,
            )
        )
        if category is None:
            raise AuthError("Category not found", status_code=404)

    txn = Transaction(
        user_id=user_id,
        account_id=payload.account_id,
        category_id=payload.category_id,
        txn_type=payload.txn_type,
        amount=payload.amount,
        currency_code=account.currency_code,
        occurred_on=payload.occurred_on,
        note=payload.note,
        merchant=payload.merchant,
        client_key=payload.client_key,
    )
    amount = Decimal(payload.amount)
    if payload.txn_type == "expense":
        account.balance = Decimal(account.balance) - amount
    else:
        account.balance = Decimal(account.balance) + amount
    db.add(txn)
    if payload.txn_type == "expense":
        db.flush()
        check_budget_alert(db, user_id, payload.category_id, payload.occurred_on)
    db.commit()
    db.refresh(txn)
    return txn


def create_category(db: Session, user_id: UUID, payload: CategoryCreate) -> Category:
    existing = db.scalar(
        select(Category).where(Category.user_id == user_id, Category.name == payload.name)
    )
    if existing is not None:
        raise AuthError("A category with this name already exists", status_code=409)
    category = Category(
        user_id=user_id,
        name=payload.name,
        kind=payload.kind,
        icon=payload.icon,
    )
    db.add(category)
    db.commit()
    db.refresh(category)
    return category


def credit_settlement(db: Session, iou: Iou, amount: Decimal) -> None:
    """Money paid back on a shared expense returns to (or leaves) the account that paid the bill."""
    if iou.transaction_id is None:
        return  # written down by hand: no account was ever involved
    account = db.scalar(
        select(Account)
        .join(Transaction, Transaction.account_id == Account.id)
        .where(Transaction.id == iou.transaction_id, Account.user_id == iou.owner_user_id)
    )
    if account is not None:
        account.balance = Decimal(account.balance) + (amount if iou.direction == "they_owe" else -amount)


def to_transaction_public(db: Session, txn: Transaction) -> TransactionPublic:
    account_name = db.scalar(select(Account.name).where(Account.id == txn.account_id))
    category_name = None
    if txn.category_id is not None:
        category_name = db.scalar(select(Category.name).where(Category.id == txn.category_id))
    item = TransactionPublic.model_validate(txn)
    item.account_name = account_name
    item.category_name = category_name
    return item


def list_categories(db: Session, user_id: UUID, *, kind: str | None = None) -> list[Category]:
    stmt = select(Category).where(Category.user_id == user_id).order_by(Category.name.asc())
    if kind:
        stmt = stmt.where(Category.kind == kind)
    return list(db.scalars(stmt).all())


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
    from app.services.shared_view import attach_split_people  # local import: avoids a cycle

    attach_split_people(db, user_id, items)
    return items


def home_summary(db: Session, user_id: UUID, currency: str | None = None) -> HomeSummary:
    """`currency` is the profile's currency when the caller already has the user (saves a round trip)."""
    accounts = list_accounts(db, user_id)
    spendable = sum(
        (a.balance for a in accounts if a.account_type in ASSET_TYPES),
        Decimal("0.00"),
    )
    return HomeSummary(
        spendable_today=spendable,
        currency_code=currency or user_currency(db, user_id),
        accounts=[AccountPublic.model_validate(a) for a in accounts],
        recent_transactions=list_recent_transactions(db, user_id),
    )
