"""Monthly budgets."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.budget import Budget
from app.models.category import Category
from app.models.transaction import Transaction
from app.schemas.v1_extra import BudgetCreate, BudgetPublic
from app.services import plan
from app.services.auth import AuthError


def category_spend(db: Session, user_id: UUID, category_id: UUID, year: int, month: int) -> Decimal:
    start = date(year, month, 1)
    if month == 12:
        end = date(year + 1, 1, 1)
    else:
        end = date(year, month + 1, 1)
    total = db.scalar(
        select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            Transaction.user_id == user_id,
            Transaction.category_id == category_id,
            Transaction.txn_type == "expense",
            Transaction.occurred_on >= start,
            Transaction.occurred_on < end,
        )
    )
    return Decimal(total or 0)


def create_budget(db: Session, user_id: UUID, payload: BudgetCreate) -> Budget:
    cat = db.scalar(
        select(Category).where(Category.id == payload.category_id, Category.user_id == user_id)
    )
    if cat is None:
        raise AuthError("Category not found", status_code=404)
    existing = db.scalar(
        select(Budget).where(
            Budget.user_id == user_id,
            Budget.category_id == payload.category_id,
            Budget.year == payload.year,
            Budget.month == payload.month,
        )
    )
    if existing:
        existing.limit_amount = Decimal(payload.limit_amount)
        db.commit()
        db.refresh(existing)
        return existing
    plan.check(db, user_id, "budgets", year=payload.year, month=payload.month)
    budget = Budget(
        user_id=user_id,
        category_id=payload.category_id,
        year=payload.year,
        month=payload.month,
        limit_amount=Decimal(payload.limit_amount),
    )
    db.add(budget)
    db.commit()
    db.refresh(budget)
    return budget


def list_budgets(db: Session, user_id: UUID, year: int, month: int) -> list[BudgetPublic]:
    rows = db.execute(
        select(Budget, Category.name)
        .join(Category, Category.id == Budget.category_id)
        .where(Budget.user_id == user_id, Budget.year == year, Budget.month == month)
    ).all()
    items: list[BudgetPublic] = []
    for budget, name in rows:
        spent = category_spend(db, user_id, budget.category_id, year, month)
        limit = Decimal(budget.limit_amount)
        pct = float(spent / limit * 100) if limit else 0.0
        item = BudgetPublic.model_validate(budget)
        item.category_name = name
        item.spent_amount = spent
        item.progress_pct = round(pct, 1)
        item.warning = pct >= 80
        items.append(item)
    return items
