"""Savings goals."""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.budget import SavingsGoal
from app.schemas.v1_extra import SavingsContribute, SavingsCreate, SavingsPublic, SavingsUpdate
from app.services import plan
from app.services.auth import AuthError


def create_savings(db: Session, user_id: UUID, payload: SavingsCreate) -> SavingsGoal:
    plan.check(db, user_id, "goals")
    goal = SavingsGoal(
        user_id=user_id,
        name=payload.name.strip(),
        target_amount=Decimal(payload.target_amount),
        current_amount=Decimal(payload.current_amount),
    )
    db.add(goal)
    db.commit()
    db.refresh(goal)
    return goal


def list_savings(db: Session, user_id: UUID) -> list[SavingsPublic]:
    rows = db.scalars(
        select(SavingsGoal).where(SavingsGoal.user_id == user_id).order_by(SavingsGoal.created_at.desc())
    ).all()
    items: list[SavingsPublic] = []
    for g in rows:
        target = Decimal(g.target_amount)
        current = Decimal(g.current_amount)
        pct = float(current / target * 100) if target else 0.0
        item = SavingsPublic.model_validate(g)
        item.progress_pct = round(min(pct, 100.0), 1)
        items.append(item)
    return items


def contribute_savings(
    db: Session, user_id: UUID, goal_id: UUID, payload: SavingsContribute
) -> SavingsGoal:
    goal = db.scalar(select(SavingsGoal).where(SavingsGoal.id == goal_id, SavingsGoal.user_id == user_id))
    if goal is None:
        raise AuthError("Savings goal not found", status_code=404)
    goal.current_amount = Decimal(goal.current_amount) + Decimal(payload.amount)
    db.commit()
    db.refresh(goal)
    return goal


def _get_goal(db: Session, user_id: UUID, goal_id: UUID) -> SavingsGoal:
    goal = db.scalar(select(SavingsGoal).where(SavingsGoal.id == goal_id, SavingsGoal.user_id == user_id))
    if goal is None:
        raise AuthError("Savings goal not found", status_code=404)
    return goal


def withdraw_savings(
    db: Session, user_id: UUID, goal_id: UUID, payload: SavingsContribute
) -> SavingsGoal:
    goal = _get_goal(db, user_id, goal_id)
    if Decimal(payload.amount) > Decimal(goal.current_amount):
        raise AuthError("Cannot withdraw more than is saved", status_code=422)
    goal.current_amount = Decimal(goal.current_amount) - Decimal(payload.amount)
    db.commit()
    db.refresh(goal)
    return goal


def update_savings(db: Session, user_id: UUID, goal_id: UUID, payload: SavingsUpdate) -> SavingsGoal:
    goal = _get_goal(db, user_id, goal_id)
    if payload.name is not None:
        goal.name = payload.name.strip()
    if payload.target_amount is not None:
        goal.target_amount = Decimal(payload.target_amount)
    db.commit()
    db.refresh(goal)
    return goal


def delete_savings(db: Session, user_id: UUID, goal_id: UUID) -> None:
    goal = _get_goal(db, user_id, goal_id)
    db.delete(goal)
    db.commit()
