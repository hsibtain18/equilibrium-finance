"""Trips and groups."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.group import ExpenseGroup, ExpenseGroupMember
from app.models.person import Person
from app.schemas.v1_extra import GroupCreate, GroupPublic
from app.services import plan
from app.services.auth import AuthError


def create_group(db: Session, user_id: UUID, payload: GroupCreate) -> ExpenseGroup:
    plan.check(db, user_id, "trips")
    group = ExpenseGroup(
        name=payload.name.strip(),
        group_type=payload.group_type,
        created_by=user_id,
        status="active",
    )
    db.add(group)
    db.flush()
    db.add(ExpenseGroupMember(group_id=group.id, user_id=user_id, role="owner"))
    for pid in payload.member_person_ids:
        person = db.scalar(
            select(Person).where(Person.id == pid, Person.owner_user_id == user_id)
        )
        if person is None:
            raise AuthError("Person not found for group member", status_code=404)
        db.add(
            ExpenseGroupMember(
                group_id=group.id,
                person_id=person.id,
                user_id=person.linked_user_id,
                role="member",
            )
        )
    db.commit()
    db.refresh(group)
    return group


def user_in_group(db: Session, user_id: UUID, group_id: UUID) -> bool:
    if db.scalar(
        select(ExpenseGroup.id).where(ExpenseGroup.id == group_id, ExpenseGroup.created_by == user_id)
    ):
        return True
    return (
        db.scalar(
            select(ExpenseGroupMember.id).where(
                ExpenseGroupMember.group_id == group_id,
                ExpenseGroupMember.user_id == user_id,
            )
        )
        is not None
    )


def list_groups(db: Session, user_id: UUID) -> list[GroupPublic]:
    groups = db.scalars(
        select(ExpenseGroup)
        .join(ExpenseGroupMember, ExpenseGroupMember.group_id == ExpenseGroup.id)
        .where(or_(ExpenseGroupMember.user_id == user_id, ExpenseGroup.created_by == user_id))
        .distinct()
        .order_by(ExpenseGroup.created_at.desc())
    ).all()
    items: list[GroupPublic] = []
    for g in groups:
        count = db.scalar(
            select(func.count()).select_from(ExpenseGroupMember).where(ExpenseGroupMember.group_id == g.id)
        ) or 0
        item = GroupPublic.model_validate(g)
        item.member_count = int(count)
        items.append(item)
    return items
