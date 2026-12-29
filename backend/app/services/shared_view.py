"""What people see of each other: profile photos, and expenses someone else added."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from app.models.person import Person
from app.models.split import TransactionSplit
from app.models.transaction import Transaction
from app.models.user import User
from app.schemas.ledger import SplitPerson, TransactionPublic
from app.schemas.v1_extra import PersonPublic


def friend_avatars(db: Session, owner_id: UUID) -> dict[UUID, str]:
    """Photos by user id: your own, and friends who also have you as a contact.

    Typing someone's email into your contacts is not enough to see their photo.
    """
    mine, theirs = aliased(Person), aliased(Person)
    rows = db.execute(
        select(User.id, User.avatar_url)
        .join(mine, mine.linked_user_id == User.id)
        .join(theirs, (theirs.owner_user_id == User.id) & (theirs.linked_user_id == owner_id))
        .where(mine.owner_user_id == owner_id, User.avatar_url.is_not(None))
    ).all()
    photos = {user_id: url for user_id, url in rows}
    own = db.scalar(select(User.avatar_url).where(User.id == owner_id))
    if own:
        photos[owner_id] = own
    return photos


def person_public(person: Person, photos: dict[UUID, str]) -> PersonPublic:
    item = PersonPublic.model_validate(person)
    item.avatar_url = photos.get(person.linked_user_id) if person.linked_user_id else None
    return item


def attach_split_people(db: Session, user_id: UUID, items: list[TransactionPublic]) -> None:
    """Name (and photo) of everyone each expense is split with, in one query for the whole list."""
    if not items:
        return
    rows = db.execute(
        select(TransactionSplit.transaction_id, Person.display_name, Person.linked_user_id)
        .join(Person, Person.id == TransactionSplit.person_id)
        .where(TransactionSplit.transaction_id.in_([i.id for i in items]))
        .order_by(Person.display_name)
    ).all()
    if not rows:
        return
    photos = friend_avatars(db, user_id)
    people: dict[UUID, list[SplitPerson]] = {}
    for txn_id, name, linked in rows:
        people.setdefault(txn_id, []).append(
            SplitPerson(name=name, avatar_url=photos.get(linked) if linked else None)
        )
    for item in items:
        item.split_people = people.get(item.id, [])


def is_split_with(db: Session, user_id: UUID, txn: Transaction) -> bool:
    """The expense has a share for this user, and they accepted the friend who added it."""
    if db.scalar(
        select(TransactionSplit.id)
        .where(TransactionSplit.transaction_id == txn.id, TransactionSplit.user_id == user_id)
        .limit(1)
    ):
        return True
    contact = aliased(Person)
    share = db.scalar(
        select(TransactionSplit.id)
        .join(contact, contact.id == TransactionSplit.person_id)
        .where(TransactionSplit.transaction_id == txn.id, contact.linked_user_id == user_id)
        .limit(1)
    )
    if share is None:
        return False
    return (
        db.scalar(
            select(Person.id)
            .where(
                Person.owner_user_id == user_id,
                Person.linked_user_id == txn.user_id,
                Person.status == "on_app",
            )
            .limit(1)
        )
        is not None
    )
