from __future__ import annotations

import csv
import io
import json
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.audit import AppNotification, OfflineDraft, TransactionEdit
from app.models.budget import Budget, SavingsGoal
from app.models.category import Category
from app.models.group import ExpenseGroup, ExpenseGroupMember
from app.models.iou import Iou, IouSettlement
from app.models.person import Person
from app.models.split import TransactionSplit
from app.models.transaction import Transaction
from app.models.user import User
from app.schemas.ledger import TransactionPublic
from app.services.budget_alerts import check_budget_alert
from app.schemas.v1_extra import (
    BudgetCreate,
    BudgetPublic,
    ExpenseCreateV2,
    GroupCreate,
    GroupPublic,
    IouCreate,
    IouPublic,
    NotificationPublic,
    OfflineDraftCreate,
    OfflineDraftPublic,
    PersonCreate,
    PersonPublic,
    SavingsContribute,
    SavingsCreate,
    SavingsPublic,
    SavingsUpdate,
    SettleIou,
    SplitLine,
    TransactionEditPublic,
    TransactionUpdate,
    TransferCreate,
)
from app.services.auth import AuthError
from app.services.ledger import already_saved
from app.services.profile import user_currency


def create_transfer(db: Session, user_id: UUID, payload: TransferCreate) -> Transaction:
    if saved := already_saved(db, user_id, payload.client_key):
        return saved
    from_acc = db.scalar(
        select(Account).where(Account.id == payload.from_account_id, Account.user_id == user_id)
    )
    to_acc = db.scalar(
        select(Account).where(Account.id == payload.to_account_id, Account.user_id == user_id)
    )
    if from_acc is None or to_acc is None:
        raise AuthError("Account not found", status_code=404)
    if from_acc.currency_code != to_acc.currency_code:
        raise AuthError("Currency mismatch between accounts", status_code=400)

    amount = Decimal(payload.amount)
    from_acc.balance = Decimal(from_acc.balance) - amount
    to_acc.balance = Decimal(to_acc.balance) + amount
    txn = Transaction(
        user_id=user_id,
        account_id=from_acc.id,
        transfer_account_id=to_acc.id,
        txn_type="transfer",
        amount=amount,
        currency_code=from_acc.currency_code,
        occurred_on=payload.occurred_on,
        note=payload.note or f"Transfer to {to_acc.name}",
        client_key=payload.client_key,
    )
    db.add(txn)
    db.commit()
    db.refresh(txn)
    return txn


def _resolve_splits(
    user_id: UUID,
    total: Decimal,
    mode: str,
    lines: list[SplitLine],
) -> list[dict]:
    if not lines:
        return []

    prepared: list[dict] = []
    for line in lines:
        is_self = line.user_id == user_id or (line.person_id is None and line.user_id is None)
        prepared.append(
            {
                "person_id": line.person_id,
                "user_id": line.user_id,
                "shares": line.shares,
                "percent": Decimal(line.percent) if line.percent is not None else None,
                "amount": Decimal(line.amount) if line.amount is not None else None,
                "is_self": is_self,
                "is_payer": line.is_payer or line.paid_amount is not None,
                "paid_amount": Decimal(line.paid_amount) if line.paid_amount is not None else None,
            }
        )

    if mode == "exact":
        if any(p["amount"] is None for p in prepared):
            raise AuthError("exact splits require amount on each line", status_code=400)
    elif mode == "equal":
        share = (total / Decimal(len(prepared))).quantize(Decimal("0.01"))
        running = Decimal("0.00")
        for idx, p in enumerate(prepared):
            if idx == len(prepared) - 1:
                p["amount"] = total - running
            else:
                p["amount"] = share
                running += share
    elif mode == "percent":
        if any(p["percent"] is None for p in prepared):
            raise AuthError("percent splits require percent on each line", status_code=400)
        pct_sum = sum((p["percent"] for p in prepared), Decimal("0"))
        if pct_sum != Decimal("100"):
            raise AuthError("percent splits must total 100", status_code=400)
        running = Decimal("0.00")
        for idx, p in enumerate(prepared):
            if idx == len(prepared) - 1:
                p["amount"] = total - running
            else:
                p["amount"] = (total * p["percent"] / Decimal("100")).quantize(Decimal("0.01"))
                running += p["amount"]
    elif mode == "shares":
        share_total = sum((p["shares"] for p in prepared), 0)
        if share_total <= 0:
            raise AuthError("shares must be > 0", status_code=400)
        running = Decimal("0.00")
        for idx, p in enumerate(prepared):
            if idx == len(prepared) - 1:
                p["amount"] = total - running
            else:
                p["amount"] = (total * Decimal(p["shares"]) / Decimal(share_total)).quantize(
                    Decimal("0.01")
                )
                running += p["amount"]

    split_total = sum((Decimal(p["amount"]) for p in prepared), Decimal("0"))
    if split_total != total:
        raise AuthError("Split amounts must equal expense amount", status_code=400)
    return prepared


def _check_split_people(db: Session, user_id: UUID, lines: list[dict]) -> None:
    """Only the payer's own contacts can be on a split; nobody else's people or accounts."""
    person_ids = {ln["person_id"] for ln in lines if not ln["is_self"] and ln["person_id"] is not None}
    if person_ids:
        found = set(
            db.scalars(
                select(Person.id).where(Person.id.in_(person_ids), Person.owner_user_id == user_id)
            ).all()
        )
        if found != person_ids:
            raise AuthError("Person not found", status_code=404)
    other_users = {
        ln["user_id"] for ln in lines if ln.get("user_id") not in (None, user_id) and ln["person_id"] is None
    }
    if other_users:
        linked = set(
            db.scalars(
                select(Person.linked_user_id).where(
                    Person.owner_user_id == user_id, Person.linked_user_id.in_(other_users)
                )
            ).all()
        )
        if linked != other_users:
            raise AuthError("Person not found", status_code=404)


def create_expense_v2(db: Session, user_id: UUID, payload: ExpenseCreateV2) -> Transaction:
    if saved := already_saved(db, user_id, payload.client_key):
        return saved
    account = db.scalar(
        select(Account).where(Account.id == payload.account_id, Account.user_id == user_id)
    )
    if account is None:
        raise AuthError("Account not found", status_code=404)
    if payload.category_id is not None:
        category = db.scalar(
            select(Category).where(Category.id == payload.category_id, Category.user_id == user_id)
        )
        if category is None:
            raise AuthError("Category not found", status_code=404)
    if payload.group_id is not None and not _user_in_group(db, user_id, payload.group_id):
        raise AuthError("Group not found", status_code=404)

    amount = Decimal(payload.amount)
    resolved_splits = _resolve_splits(user_id, amount, payload.split_mode, payload.splits)
    _check_split_people(db, user_id, resolved_splits)

    txn = Transaction(
        user_id=user_id,
        account_id=account.id,
        category_id=payload.category_id,
        group_id=payload.group_id,
        txn_type="expense",
        amount=amount,
        currency_code=account.currency_code,
        occurred_on=payload.occurred_on,
        note=payload.note,
        merchant=payload.merchant,
        tags=payload.tags,
        receipt_url=payload.receipt_url,
        client_key=payload.client_key,
    )
    account.balance = Decimal(account.balance) - amount
    db.add(txn)
    db.flush()

    payer_ids = set(payload.payer_person_ids)
    label = txn.note or txn.merchant or "Split expense"
    for line in resolved_splits:
        is_self = line["is_self"]
        split_amount = Decimal(line["amount"])
        co_payer = not is_self and (line["person_id"] in payer_ids or bool(line.get("is_payer")))
        # A co-payer paid their share unless they told us how much they actually handed over.
        paid = None
        if co_payer:
            paid = line["paid_amount"] if line.get("paid_amount") is not None else split_amount
        db.add(
            TransactionSplit(
                transaction_id=txn.id,
                person_id=None if is_self else line["person_id"],
                user_id=user_id if is_self else line.get("user_id"),
                share_type=payload.split_mode,
                shares=line["shares"],
                amount=split_amount,
                is_payer=co_payer,
                paid_amount=paid,
            )
        )
        # Whatever they still owe (or are owed back) becomes an IOU with that person.
        if not is_self and line["person_id"] is not None:
            owed = split_amount - (paid or Decimal("0"))
            if owed > 0:
                _ensure_iou_from_split(db, user_id, line["person_id"], owed, label, transaction_id=txn.id)
            elif owed < 0:
                _ensure_iou_from_split(
                    db, user_id, line["person_id"], -owed, label, direction="i_owe", transaction_id=txn.id
                )

    _maybe_budget_warning(db, user_id, payload.category_id, payload.occurred_on)
    db.commit()
    db.refresh(txn)
    if payload.group_id is not None or resolved_splits:
        from app.services.shared_expenses import notify_shared_expense  # local import: avoids a cycle

        notify_shared_expense(db, user_id, txn, resolved_splits)
        db.refresh(txn)
    return txn


def _ensure_iou_from_split(
    db: Session,
    owner_id: UUID,
    person_id: UUID,
    amount: Decimal,
    note: str | None,
    direction: str = "they_owe",
    transaction_id: UUID | None = None,
) -> None:
    person = db.scalar(
        select(Person).where(Person.id == person_id, Person.owner_user_id == owner_id)
    )
    if person is None:
        return
    iou = Iou(
        owner_user_id=owner_id,
        person_id=person_id,
        transaction_id=transaction_id,
        direction=direction,
        amount=amount,
        remaining_amount=amount,
        note=note or "Split expense",
        status="open",
    )
    db.add(iou)
    currency = user_currency(db, owner_id)
    body = (
        f"{person.display_name} owes you {currency} {amount}"
        if direction == "they_owe"
        else f"You owe {person.display_name} {currency} {amount}"
    )
    db.add(
        AppNotification(
            user_id=owner_id,
            title="IOU created from split",
            body=body,
            kind="iou",
        )
    )


def _maybe_budget_warning(
    db: Session, user_id: UUID, category_id: UUID | None, occurred_on: date
) -> None:
    check_budget_alert(db, user_id, category_id, occurred_on)


def search_transactions(
    db: Session,
    user_id: UUID,
    *,
    q: str | None = None,
    txn_type: str | None = None,
    account_id: UUID | None = None,
    category_id: UUID | None = None,
    tag: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    min_amount: Decimal | None = None,
    max_amount: Decimal | None = None,
    limit: int = 50,
) -> list[TransactionPublic]:
    stmt = (
        select(Transaction, Account.name, Category.name)
        .join(Account, Account.id == Transaction.account_id)
        .outerjoin(Category, Category.id == Transaction.category_id)
        .where(Transaction.user_id == user_id)
    )
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Transaction.note.ilike(like),
                Transaction.merchant.ilike(like),
                Transaction.tags.ilike(like),
                Category.name.ilike(like),
            )
        )
    if min_amount is not None:
        stmt = stmt.where(Transaction.amount >= min_amount)
    if max_amount is not None:
        stmt = stmt.where(Transaction.amount <= max_amount)
    if txn_type:
        stmt = stmt.where(Transaction.txn_type == txn_type)
    if account_id:
        stmt = stmt.where(Transaction.account_id == account_id)
    if category_id:
        stmt = stmt.where(Transaction.category_id == category_id)
    if tag:
        stmt = stmt.where(Transaction.tags.ilike(f"%{tag.strip()}%"))
    if date_from:
        stmt = stmt.where(Transaction.occurred_on >= date_from)
    if date_to:
        stmt = stmt.where(Transaction.occurred_on <= date_to)

    rows = db.execute(
        stmt.order_by(Transaction.occurred_on.desc(), Transaction.created_at.desc()).limit(limit)
    ).all()
    items: list[TransactionPublic] = []
    for txn, account_name, category_name in rows:
        item = TransactionPublic.model_validate(txn)
        item.account_name = account_name
        item.category_name = category_name
        items.append(item)
    return items


def export_transactions_csv(db: Session, user_id: UUID) -> str:
    rows = search_transactions(db, user_id, limit=1000)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        ["id", "date", "type", "amount", "currency", "account", "category", "merchant", "note", "tags"]
    )
    for t in rows:
        writer.writerow(
            [
                str(t.id),
                t.occurred_on.isoformat(),
                t.txn_type,
                str(t.amount),
                t.currency_code,
                t.account_name or "",
                t.category_name or "",
                t.merchant or "",
                t.note or "",
                getattr(t, "tags", None) or "",
            ]
        )
    return buf.getvalue()


def update_transaction(
    db: Session, user_id: UUID, txn_id: UUID, payload: TransactionUpdate
) -> Transaction:
    txn = db.scalar(select(Transaction).where(Transaction.id == txn_id, Transaction.user_id == user_id))
    if txn is None:
        raise AuthError("Transaction not found", status_code=404)
    if txn.txn_type == "transfer":
        raise AuthError("Edit transfer via dedicated flow later", status_code=400)

    changes: list[str] = []
    account = db.scalar(select(Account).where(Account.id == txn.account_id))
    if account is None:
        raise AuthError("Account not found", status_code=404)

    if payload.amount is not None and Decimal(payload.amount) != Decimal(txn.amount):
        delta = Decimal(payload.amount) - Decimal(txn.amount)
        if txn.txn_type == "expense":
            account.balance = Decimal(account.balance) - delta
        else:
            account.balance = Decimal(account.balance) + delta
        changes.append(f"amount {txn.amount}→{payload.amount}")
        txn.amount = Decimal(payload.amount)

    for field in ("note", "merchant", "tags", "receipt_url", "occurred_on", "category_id"):
        new_val = getattr(payload, field)
        if new_val is not None and getattr(txn, field) != new_val:
            changes.append(f"{field} updated")
            setattr(txn, field, new_val)

    if changes:
        db.add(
            TransactionEdit(
                transaction_id=txn.id,
                edited_by=user_id,
                change_summary="; ".join(changes),
            )
        )
    db.commit()
    db.refresh(txn)
    return txn


def delete_transaction(db: Session, user_id: UUID, txn_id: UUID) -> None:
    """Remove a personal transaction and put its money back on the account(s).

    Shared expenses (split lines, IOUs or a trip) touch other people's ledgers, so they are
    refused here; the user edits or settles those instead.
    """
    txn = db.scalar(select(Transaction).where(Transaction.id == txn_id, Transaction.user_id == user_id))
    if txn is None:
        raise AuthError("Transaction not found", status_code=404)
    shared = (
        txn.group_id is not None
        or db.scalar(select(func.count()).select_from(TransactionSplit).where(TransactionSplit.transaction_id == txn.id))
        or db.scalar(select(func.count()).select_from(Iou).where(Iou.transaction_id == txn.id))
    )
    if shared:
        raise AuthError("This expense is shared with other people, so it can't be deleted here.", status_code=409)

    amount = Decimal(txn.amount)
    account = db.scalar(select(Account).where(Account.id == txn.account_id))
    if account is not None:
        if txn.txn_type == "expense":
            account.balance = Decimal(account.balance) + amount
        elif txn.txn_type == "income":
            account.balance = Decimal(account.balance) - amount
        elif txn.txn_type == "transfer":
            account.balance = Decimal(account.balance) + amount
    if txn.txn_type == "transfer" and txn.transfer_account_id is not None:
        target = db.scalar(select(Account).where(Account.id == txn.transfer_account_id))
        if target is not None:
            target.balance = Decimal(target.balance) - amount
    db.delete(txn)
    db.commit()


def list_edits(db: Session, user_id: UUID, txn_id: UUID) -> list[TransactionEditPublic]:
    txn = db.scalar(select(Transaction).where(Transaction.id == txn_id, Transaction.user_id == user_id))
    if txn is None:
        raise AuthError("Transaction not found", status_code=404)
    rows = db.scalars(
        select(TransactionEdit)
        .where(TransactionEdit.transaction_id == txn_id)
        .order_by(TransactionEdit.created_at.desc())
    ).all()
    return [TransactionEditPublic.model_validate(r) for r in rows]


def create_person(db: Session, user_id: UUID, payload: PersonCreate) -> Person:
    status = "name_only"
    linked: UUID | None = None
    if payload.email:
        other = db.scalar(select(User).where(User.email == payload.email.strip().lower()))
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
    return [PersonPublic.model_validate(p) for p in rows]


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
    db.add(
        AppNotification(
            user_id=user_id,
            title="IOU recorded",
            body=f"{person.display_name}: {payload.direction.replace('_', ' ')} {user_currency(db, user_id)} {amount}",
            kind="iou",
        )
    )
    db.commit()
    db.refresh(iou)
    return iou


def list_ious(db: Session, user_id: UUID) -> list[IouPublic]:
    rows = db.execute(
        select(Iou, Person.display_name)
        .join(Person, Person.id == Iou.person_id)
        .where(Iou.owner_user_id == user_id)
        .order_by(Iou.created_at.desc())
    ).all()
    items: list[IouPublic] = []
    for iou, name in rows:
        item = IouPublic.model_validate(iou)
        item.person_name = name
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


def create_group(db: Session, user_id: UUID, payload: GroupCreate) -> ExpenseGroup:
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


def _user_in_group(db: Session, user_id: UUID, group_id: UUID) -> bool:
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


def _category_spend(db: Session, user_id: UUID, category_id: UUID, year: int, month: int) -> Decimal:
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
        spent = _category_spend(db, user_id, budget.category_id, year, month)
        limit = Decimal(budget.limit_amount)
        pct = float(spent / limit * 100) if limit else 0.0
        item = BudgetPublic.model_validate(budget)
        item.category_name = name
        item.spent_amount = spent
        item.progress_pct = round(pct, 1)
        item.warning = pct >= 80
        items.append(item)
    return items


def create_savings(db: Session, user_id: UUID, payload: SavingsCreate) -> SavingsGoal:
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


def list_notifications(db: Session, user_id: UUID) -> list[NotificationPublic]:
    rows = db.scalars(
        select(AppNotification)
        .where(AppNotification.user_id == user_id)
        .order_by(AppNotification.created_at.desc())
        .limit(50)
    ).all()
    return [NotificationPublic.model_validate(n) for n in rows]


def mark_notification_read(db: Session, user_id: UUID, notif_id: UUID) -> NotificationPublic:
    n = db.scalar(
        select(AppNotification).where(AppNotification.id == notif_id, AppNotification.user_id == user_id)
    )
    if n is None:
        raise AuthError("Notification not found", status_code=404)
    n.is_read = True
    db.commit()
    db.refresh(n)
    return NotificationPublic.model_validate(n)


def queue_offline_draft(db: Session, user_id: UUID, payload: OfflineDraftCreate) -> OfflineDraft:
    try:
        json.loads(payload.payload_json)
    except json.JSONDecodeError as exc:
        raise AuthError("payload_json must be valid JSON", status_code=400) from exc
    draft = OfflineDraft(user_id=user_id, payload_json=payload.payload_json, status="queued")
    db.add(draft)
    db.commit()
    db.refresh(draft)
    return draft


def list_offline_drafts(db: Session, user_id: UUID) -> list[OfflineDraftPublic]:
    rows = db.scalars(
        select(OfflineDraft)
        .where(OfflineDraft.user_id == user_id)
        .order_by(OfflineDraft.created_at.desc())
    ).all()
    return [OfflineDraftPublic.model_validate(d) for d in rows]


def push_offline_drafts(db: Session, user_id: UUID) -> dict:
    drafts = db.scalars(
        select(OfflineDraft).where(OfflineDraft.user_id == user_id, OfflineDraft.status == "queued")
    ).all()
    pushed = 0
    for draft in drafts:
        data = json.loads(draft.payload_json)
        kind = data.get("kind")
        if kind == "expense":
            create_expense_v2(
                db,
                user_id,
                ExpenseCreateV2(
                    account_id=UUID(data["account_id"]),
                    category_id=UUID(data["category_id"]) if data.get("category_id") else None,
                    amount=Decimal(str(data["amount"])),
                    occurred_on=date.fromisoformat(data["occurred_on"]),
                    note=data.get("note"),
                    merchant=data.get("merchant"),
                    tags=data.get("tags"),
                    splits=[SplitLine(**s) for s in data.get("splits", [])],
                ),
            )
            draft.status = "pushed"
            pushed += 1
        else:
            draft.status = "skipped"
    db.commit()
    return {"pushed": pushed, "total": len(drafts)}


def register_push_stub(db: Session, user_id: UUID, endpoint: str) -> NotificationPublic:
    n = AppNotification(
        user_id=user_id,
        title="Push enabled",
        body=f"Device registered (stub): {endpoint[:64]}",
        kind="push",
    )
    db.add(n)
    db.commit()
    db.refresh(n)
    return NotificationPublic.model_validate(n)
