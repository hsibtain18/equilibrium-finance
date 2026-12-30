from __future__ import annotations

from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.category import Category
from app.models.recurring import RecurringRule
from app.models.transaction import Transaction
from app.models.user import User
from app.schemas.recurring import RecurringCreate, RecurringPublic, RecurringRunResult, RecurringUpdate
from app.services import plan
from app.services.auth import AuthError
from app.services.budget_alerts import check_budget_alert
from app.services.sample_data import assert_ledger_writable


def _add_months(d: date, months: int) -> date:
    year = d.year + (d.month - 1 + months) // 12
    month = (d.month - 1 + months) % 12 + 1
    day = min(d.day, monthrange(year, month)[1])
    return date(year, month, day)


def advance_date(d: date, frequency: str, interval: int) -> date:
    if frequency == "daily":
        return d + timedelta(days=interval)
    if frequency == "weekly":
        return d + timedelta(weeks=interval)
    if frequency == "monthly":
        return _add_months(d, interval)
    if frequency == "yearly":
        return _add_months(d, interval * 12)
    raise AuthError("Invalid frequency", status_code=400)


def _to_public(db: Session, rule: RecurringRule) -> RecurringPublic:
    account_name = db.scalar(select(Account.name).where(Account.id == rule.account_id))
    category_name = None
    if rule.category_id:
        category_name = db.scalar(select(Category.name).where(Category.id == rule.category_id))
    item = RecurringPublic.model_validate(rule)
    item.account_name = account_name
    item.category_name = category_name
    return item


def list_recurring(db: Session, user_id: UUID) -> list[RecurringPublic]:
    rows = db.scalars(
        select(RecurringRule)
        .where(RecurringRule.user_id == user_id)
        .order_by(RecurringRule.next_run_on.asc(), RecurringRule.created_at.desc())
    ).all()
    return [_to_public(db, r) for r in rows]


def create_recurring(db: Session, user: User, payload: RecurringCreate) -> RecurringPublic:
    assert_ledger_writable(db, user)

    account = db.scalar(
        select(Account).where(Account.id == payload.account_id, Account.user_id == user.id)
    )
    if account is None:
        raise AuthError("Account not found", status_code=404)
    if payload.category_id is not None:
        cat = db.scalar(
            select(Category).where(Category.id == payload.category_id, Category.user_id == user.id)
        )
        if cat is None:
            raise AuthError("Category not found", status_code=404)

    plan.check(db, user.id, "recurring")
    rule = RecurringRule(
        user_id=user.id,
        account_id=payload.account_id,
        category_id=payload.category_id,
        txn_type=payload.txn_type,
        amount=payload.amount,
        currency_code=account.currency_code,
        note=payload.note,
        merchant=payload.merchant,
        frequency=payload.frequency,
        interval=payload.interval,
        start_on=payload.start_on,
        end_on=payload.end_on,
        next_run_on=payload.start_on,
        is_active=True,
    )
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return _to_public(db, rule)


def update_recurring(
    db: Session, user: User, rule_id: UUID, payload: RecurringUpdate
) -> RecurringPublic:
    assert_ledger_writable(db, user)

    rule = db.scalar(
        select(RecurringRule).where(RecurringRule.id == rule_id, RecurringRule.user_id == user.id)
    )
    if rule is None:
        raise AuthError("Recurring rule not found", status_code=404)

    data = payload.model_dump(exclude_unset=True)
    if "account_id" in data and data["account_id"] is not None:
        account = db.scalar(
            select(Account).where(Account.id == data["account_id"], Account.user_id == user.id)
        )
        if account is None:
            raise AuthError("Account not found", status_code=404)
        rule.currency_code = account.currency_code
    if "category_id" in data and data["category_id"] is not None:
        cat = db.scalar(
            select(Category).where(Category.id == data["category_id"], Category.user_id == user.id)
        )
        if cat is None:
            raise AuthError("Category not found", status_code=404)

    if data.get("is_active") and not rule.is_active:
        plan.check(db, user.id, "recurring")  # resuming takes a place again

    for key, value in data.items():
        setattr(rule, key, value)
    db.commit()
    db.refresh(rule)
    return _to_public(db, rule)


def delete_recurring(db: Session, user: User, rule_id: UUID) -> None:
    assert_ledger_writable(db, user)
    rule = db.scalar(
        select(RecurringRule).where(RecurringRule.id == rule_id, RecurringRule.user_id == user.id)
    )
    if rule is None:
        raise AuthError("Recurring rule not found", status_code=404)
    db.delete(rule)
    db.commit()


def _post_occurrence(db: Session, user_id: UUID, rule: RecurringRule, occurred_on: date) -> None:
    account = db.scalar(
        select(Account).where(Account.id == rule.account_id, Account.user_id == user_id)
    )
    if account is None:
        raise AuthError("Account not found", status_code=404)

    amount = Decimal(rule.amount)
    txn = Transaction(
        user_id=user_id,
        account_id=rule.account_id,
        category_id=rule.category_id,
        txn_type=rule.txn_type,
        amount=amount,
        currency_code=account.currency_code,
        occurred_on=occurred_on,
        note=rule.note or f"Recurring ({rule.frequency})",
        merchant=rule.merchant,
    )
    if rule.txn_type == "expense":
        account.balance = Decimal(account.balance) - amount
    else:
        account.balance = Decimal(account.balance) + amount
    db.add(txn)
    if rule.txn_type == "expense":
        db.flush()
        check_budget_alert(db, user_id, rule.category_id, occurred_on)


def run_due_recurring(db: Session, user: User, *, as_of: date | None = None) -> RecurringRunResult:
    """Create transactions for all active rules due on/before as_of (catch-up capped)."""
    assert_ledger_writable(db, user)

    today = as_of or date.today()
    rules = list(
        db.scalars(
            select(RecurringRule).where(
                RecurringRule.user_id == user.id,
                RecurringRule.is_active.is_(True),
                RecurringRule.next_run_on <= today,
            )
            .with_for_update()
        ).all()
    )

    created = 0
    for rule in rules:
        safety = 0
        while rule.next_run_on <= today and safety < 36:
            if rule.end_on and rule.next_run_on > rule.end_on:
                rule.is_active = False
                break
            _post_occurrence(db, user.id, rule, rule.next_run_on)
            created += 1
            nxt = advance_date(rule.next_run_on, rule.frequency, rule.interval)
            rule.next_run_on = nxt
            if rule.end_on and nxt > rule.end_on:
                rule.is_active = False
                break
            safety += 1
    db.commit()
    return RecurringRunResult(created=created, rules_processed=len(rules))
