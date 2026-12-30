"""People you share with, and what you owe each other."""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.audit import AppNotification
from app.models.iou import Iou, IouSettlement
from app.models.person import Person
from app.models.user import User
from app.schemas.v1_extra import IouCreate, IouPublic, PersonCreate, PersonPublic, SettleIou
from app.services.auth import AuthError
from app.services.ledger import credit_settlement
from app.services.profile import user_currency, user_money
from app.services.shared_view import friend_avatars, person_public


def create_person(db: Session, user_id: UUID, payload: PersonCreate) -> Person:
    status = "name_only"
    linked: UUID | None = None
    if payload.email:
        other = db.scalar(
            select(User).where(User.email == payload.email.strip().lower(), User.email_verified.is_(True))
        )
        if other is not None:
            status = "on_app"
            linked = other.id
        elif payload.invite:
            status = "invited"
    elif payload.phone and payload.invite:
        status = "invited"
    elif payload.invite and not payload.email and not payload.phone:
        status = "name_only"

    person = Person(
        owner_user_id=user_id,
        linked_user_id=linked,
        display_name=payload.display_name,
        email=payload.email.strip().lower() if payload.email else None,
        phone=payload.phone,
        status=status,
    )
    db.add(person)
    db.commit()
    db.refresh(person)
    if status == "invited" and (person.email or person.phone):
        from app.services.gaps import queue_invite  # local import: gaps imports this module

        queue_invite(db, user_id, person.id)  # sends the email + records the notification
        db.refresh(person)
    return person


def list_people(db: Session, user_id: UUID) -> list[PersonPublic]:
    rows = db.scalars(
        select(Person)
        .where(Person.owner_user_id == user_id, Person.is_archived.is_(False))
        .order_by(Person.display_name.asc())
    ).all()
    photos = friend_avatars(db, user_id)
    return [person_public(p, photos) for p in rows]


def create_iou(db: Session, user_id: UUID, payload: IouCreate) -> Iou:
    person = db.scalar(
        select(Person).where(Person.id == payload.person_id, Person.owner_user_id == user_id)
    )
    if person is None:
        raise AuthError("Person not found", status_code=404)
    amount = Decimal(payload.amount)
    iou = Iou(
        owner_user_id=user_id,
        person_id=person.id,
        direction=payload.direction,
        amount=amount,
        remaining_amount=amount,
        note=payload.note,
        status="open",
    )
    db.add(iou)
    owed = user_money(db, user_id, amount)
    db.add(
        AppNotification(
            user_id=user_id,
            title="IOU recorded",
            body=f"{person.display_name} owes you {owed}"
            if payload.direction == "they_owe"
            else f"You owe {person.display_name} {owed}",
            kind="iou",
        )
    )
    db.commit()
    db.refresh(iou)
    return iou


def list_ious(db: Session, user_id: UUID) -> list[IouPublic]:
    rows = db.execute(
        select(Iou, Person.display_name, Person.linked_user_id)
        .join(Person, Person.id == Iou.person_id)
        .where(Iou.owner_user_id == user_id)
        .order_by(Iou.created_at.desc())
    ).all()
    photos = friend_avatars(db, user_id)
    items: list[IouPublic] = []
    for iou, name, linked in rows:
        item = IouPublic.model_validate(iou)
        item.person_name = name
        item.avatar_url = photos.get(linked)
        items.append(item)
    return items


def settle_iou(db: Session, user_id: UUID, iou_id: UUID, payload: SettleIou) -> Iou:
    iou = db.scalar(select(Iou).where(Iou.id == iou_id, Iou.owner_user_id == user_id))
    if iou is None:
        raise AuthError("IOU not found", status_code=404)
    if iou.status != "open":
        raise AuthError("IOU already settled", status_code=400)
    amount = Decimal(payload.amount)
    remaining = Decimal(iou.remaining_amount)
    if amount > remaining:
        raise AuthError("Settle amount exceeds remaining", status_code=400)
    iou.remaining_amount = remaining - amount
    db.add(IouSettlement(iou_id=iou.id, amount=amount, note=payload.note))
    credit_settlement(db, iou, amount)
    if iou.remaining_amount == 0:
        iou.status = "settled"
    db.add(
        AppNotification(
            user_id=user_id,
            title="IOU settlement",
            body=f"Settled {iou.currency_code} {amount}; remaining {iou.currency_code} {iou.remaining_amount}",
            kind="iou",
        )
    )
    db.commit()
    db.refresh(iou)
    from app.services.person_ledger import notify_counterpart  # local import: avoids a cycle

    person = db.get(Person, iou.person_id)
    owner = db.get(User, user_id)
    if person is not None and owner is not None:
        notify_counterpart(db, owner, person, amount, iou.direction)
        db.refresh(iou)
    return iou
