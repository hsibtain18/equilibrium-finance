"""Edit and delete the things people create: accounts, categories, budgets, trips, friends and IOUs.

Deleting never changes history behind someone's back: an account with entries is kept, a friend with an
open balance is kept, and a friend with past records is hidden rather than removed.
"""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.budget import Budget
from app.models.category import Category
from app.models.friend import FriendRequest
from app.models.group import ExpenseGroup, ExpenseGroupMember
from app.models.iou import Iou, IouSettlement
from app.models.merchant_memory import MerchantMemory
from app.models.person import Person
from app.models.recurring import RecurringRule
from app.models.split import TransactionSplit
from app.models.transaction import Transaction
from app.models.user import User
from app.schemas.manage import AccountUpdate, BudgetUpdate, CategoryUpdate, GroupUpdate, IouUpdate, PersonUpdate
from app.services.auth import AuthError


def _own(db: Session, model, owner_column, owner_id: UUID, item_id: UUID, what: str):
    row = db.scalar(select(model).where(model.id == item_id, owner_column == owner_id))
    if row is None:
        raise AuthError(f"{what} not found", status_code=404)
    return row


def _count(db: Session, model, *conditions) -> int:
    return int(db.scalar(select(func.count()).select_from(model).where(*conditions)) or 0)


# --- accounts --------------------------------------------------------------


def update_account(db: Session, user_id: UUID, account_id: UUID, payload: AccountUpdate) -> Account:
    account = _own(db, Account, Account.user_id, user_id, account_id, "Account")
    if payload.name is not None and payload.name != account.name:
        if _count(db, Account, Account.user_id == user_id, Account.name == payload.name):
            raise AuthError("An account with this name already exists", status_code=409)
        account.name = payload.name
    if payload.account_type is not None:
        account.account_type = payload.account_type
    if payload.balance is not None:
        account.balance = payload.balance
    db.commit()
    db.refresh(account)
    return account


def delete_account(db: Session, user_id: UUID, account_id: UUID) -> None:
    account = _own(db, Account, Account.user_id, user_id, account_id, "Account")
    entries = _count(
        db, Transaction, or_(Transaction.account_id == account.id, Transaction.transfer_account_id == account.id)
    )
    if entries:
        raise AuthError(
            f"This account has {entries} transaction{'s' if entries != 1 else ''}. Delete them first, "
            "or rename the account instead.",
            status_code=409,
        )
    if _count(db, RecurringRule, RecurringRule.account_id == account.id):
        raise AuthError("A recurring payment uses this account. Delete that first.", status_code=409)
    db.delete(account)
    db.commit()


# --- categories ------------------------------------------------------------


def update_category(db: Session, user_id: UUID, category_id: UUID, payload: CategoryUpdate) -> Category:
    category = _own(db, Category, Category.user_id, user_id, category_id, "Category")
    if payload.name is not None and payload.name != category.name:
        if _count(db, Category, Category.user_id == user_id, Category.name == payload.name):
            raise AuthError("A category with this name already exists", status_code=409)
        category.name = payload.name
    if payload.icon is not None:
        category.icon = payload.icon or None
    db.commit()
    db.refresh(category)
    return category


def delete_category(db: Session, user_id: UUID, category_id: UUID) -> None:
    """Entries stay and become uncategorised; budgets for the category go with it."""
    category = _own(db, Category, Category.user_id, user_id, category_id, "Category")
    for model in (Transaction, RecurringRule, MerchantMemory):
        db.execute(update(model).where(model.category_id == category.id).values(category_id=None))
    db.execute(delete(Budget).where(Budget.category_id == category.id))
    db.delete(category)
    db.commit()


# --- budgets ---------------------------------------------------------------


def update_budget(db: Session, user_id: UUID, budget_id: UUID, payload: BudgetUpdate) -> Budget:
    budget = _own(db, Budget, Budget.user_id, user_id, budget_id, "Budget")
    budget.limit_amount = payload.limit_amount
    db.commit()
    db.refresh(budget)
    return budget


def delete_budget(db: Session, user_id: UUID, budget_id: UUID) -> None:
    db.delete(_own(db, Budget, Budget.user_id, user_id, budget_id, "Budget"))
    db.commit()


# --- trips and groups ------------------------------------------------------


def owned_group(db: Session, user_id: UUID, group_id: UUID) -> ExpenseGroup:
    group = db.get(ExpenseGroup, group_id)
    member = _count(
        db, ExpenseGroupMember, ExpenseGroupMember.group_id == group_id, ExpenseGroupMember.user_id == user_id
    )
    if group is None or (group.created_by != user_id and not member):
        raise AuthError("Group not found", status_code=404)
    if group.created_by != user_id:
        raise AuthError("Only the person who created this group can change it", status_code=403)
    return group


def add_group_members(db: Session, user_id: UUID, group_id: UUID, person_ids: list[UUID]) -> None:
    """Add friends to a trip that already exists. Anyone already in it is left alone."""
    owned_group(db, user_id, group_id)
    members = db.scalars(select(ExpenseGroupMember).where(ExpenseGroupMember.group_id == group_id)).all()
    people = {m.person_id for m in members}
    users = {m.user_id for m in members if m.user_id}
    for person_id in person_ids:
        person = db.scalar(select(Person).where(Person.id == person_id, Person.owner_user_id == user_id))
        if person is None:
            raise AuthError("Person not found for group member", status_code=404)
        if person.id in people or (person.linked_user_id and person.linked_user_id in users):
            continue
        db.add(
            ExpenseGroupMember(
                group_id=group_id, person_id=person.id, user_id=person.linked_user_id, role="member"
            )
        )
        people.add(person.id)
        if person.linked_user_id:
            users.add(person.linked_user_id)
    db.commit()


def update_group(db: Session, user_id: UUID, group_id: UUID, payload: GroupUpdate) -> None:
    group = owned_group(db, user_id, group_id)
    if payload.name is not None:
        group.name = payload.name
    if payload.group_type is not None:
        group.group_type = payload.group_type
    db.commit()


def delete_group(db: Session, user_id: UUID, group_id: UUID) -> None:
    """The expenses stay in each person's ledger, and what people owe doesn't change."""
    group = owned_group(db, user_id, group_id)
    db.execute(update(Transaction).where(Transaction.group_id == group.id).values(group_id=None))
    db.execute(delete(ExpenseGroupMember).where(ExpenseGroupMember.group_id == group.id))
    db.delete(group)
    db.commit()


# --- friends and contacts --------------------------------------------------


def update_person(db: Session, user_id: UUID, person_id: UUID, payload: PersonUpdate) -> Person:
    person = _own(db, Person, Person.owner_user_id, user_id, person_id, "Person")
    if payload.display_name is not None:
        person.display_name = payload.display_name
    if payload.phone is not None:
        person.phone = payload.phone.strip() or None
    if payload.email is not None:
        email = payload.email.strip().lower() or None
        if email != person.email:
            if person.linked_user_id is not None:
                raise AuthError("This friend is on the app, so their email can't be changed here.", status_code=409)
            other = db.scalar(select(User).where(User.email == email, User.email_verified.is_(True))) if email else None
            person.email = email
            person.linked_user_id = other.id if other else None
            person.status = "on_app" if other else "name_only"
    db.commit()
    db.refresh(person)
    return person


def delete_person(db: Session, user_id: UUID, person_id: UUID) -> None:
    person = _own(db, Person, Person.owner_user_id, user_id, person_id, "Person")
    if _count(db, Iou, Iou.person_id == person.id, Iou.status == "open"):
        raise AuthError("Settle up with them first, or delete the IOUs.", status_code=409)

    db.execute(
        update(FriendRequest)
        .where(FriendRequest.requester_id == user_id, FriendRequest.requester_person_id == person.id,
               FriendRequest.status == "pending")
        .values(status="cancelled")
    )
    has_history = (
        _count(db, Iou, Iou.person_id == person.id)
        or _count(db, TransactionSplit, TransactionSplit.person_id == person.id)
        or _count(db, ExpenseGroupMember, ExpenseGroupMember.person_id == person.id)
    )
    if has_history:
        # Past expenses and trips keep their name; they just leave your lists.
        person.is_archived = True
    else:
        db.delete(person)
    db.commit()


# --- IOUs ------------------------------------------------------------------


def _manual_iou(db: Session, user_id: UUID, iou_id: UUID) -> Iou:
    iou = _own(db, Iou, Iou.owner_user_id, user_id, iou_id, "IOU")
    if iou.transaction_id is not None:
        raise AuthError("This IOU comes from a shared expense, so it can't be changed here.", status_code=409)
    return iou


def update_iou(db: Session, user_id: UUID, iou_id: UUID, payload: IouUpdate) -> Iou:
    iou = _manual_iou(db, user_id, iou_id)
    paid = Decimal(iou.amount) - Decimal(iou.remaining_amount)
    if payload.amount is not None:
        if payload.amount < paid:
            raise AuthError(f"{paid:,.2f} has already been paid, so the amount can't be lower.", status_code=409)
        iou.amount = payload.amount
        iou.remaining_amount = payload.amount - paid
        iou.status = "open" if iou.remaining_amount > 0 else "settled"
    if payload.direction is not None and payload.direction != iou.direction:
        if paid > 0:
            raise AuthError("Payments are recorded on this IOU, so its direction can't change.", status_code=409)
        iou.direction = payload.direction
    if payload.note is not None:
        iou.note = payload.note.strip() or None
    db.commit()
    db.refresh(iou)
    return iou


def delete_iou(db: Session, user_id: UUID, iou_id: UUID) -> None:
    iou = _manual_iou(db, user_id, iou_id)
    db.execute(delete(IouSettlement).where(IouSettlement.iou_id == iou.id))
    db.delete(iou)
    db.commit()
