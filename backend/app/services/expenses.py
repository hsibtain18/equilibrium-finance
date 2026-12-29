"""Create, change and delete expenses and transfers."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.audit import TransactionEdit
from app.models.category import Category
from app.models.iou import Iou
from app.models.split import TransactionSplit, covered_amount
from app.models.transaction import Transaction
from app.schemas.v1_extra import (
    ExpenseCreateV2,
    TransactionEditPublic,
    TransactionUpdate,
    TransferCreate,
)
from app.services.auth import AuthError
from app.services.budget_alerts import check_budget_alert
from app.services.groups import user_in_group
from app.services.ledger import already_saved
from app.services.split_lines import (
    add_split_lines,
    check_split_people,
    ensure_iou_from_split,
    resized_split,
    resolve_splits,
    sync_split_ious,
)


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
    if payload.group_id is not None and not user_in_group(db, user_id, payload.group_id):
        raise AuthError("Group not found", status_code=404)

    amount = Decimal(payload.amount)
    resolved_splits = resolve_splits(user_id, amount, payload.split_mode, payload.splits)
    check_split_people(db, user_id, resolved_splits)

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
    db.add(txn)
    db.flush()

    label = txn.note or txn.merchant or "Split expense"
    covered, owed = add_split_lines(
        db, user_id, txn, payload.split_mode, resolved_splits, set(payload.payer_person_ids)
    )
    # Friends who paid part of the bill themselves: only the rest left your account.
    account.balance = Decimal(account.balance) - (amount - covered)
    # Whatever they still owe (or are owed back) becomes an IOU with that person.
    for person_id, balance in owed.items():
        if balance:
            ensure_iou_from_split(
                db,
                user_id,
                person_id,
                abs(balance),
                label,
                direction="they_owe" if balance > 0 else "i_owe",
                transaction_id=txn.id,
            )

    _maybe_budget_warning(db, user_id, payload.category_id, payload.occurred_on)
    db.commit()
    db.refresh(txn)
    if payload.group_id is not None or resolved_splits:
        from app.services.shared_expenses import notify_shared_expense  # local import: avoids a cycle

        notify_shared_expense(db, user_id, txn, resolved_splits)
        db.refresh(txn)
    return txn


def _maybe_budget_warning(
    db: Session, user_id: UUID, category_id: UUID | None, occurred_on: date
) -> None:
    check_budget_alert(db, user_id, category_id, occurred_on)


def _account_effect(txn: Transaction, covered: Decimal) -> Decimal:
    """How the transaction moved its account: friends' own cash never touched it."""
    amount = Decimal(txn.amount)
    return amount if txn.txn_type == "income" else -(amount - covered)


def update_transaction(
    db: Session, user_id: UUID, txn_id: UUID, payload: TransactionUpdate
) -> Transaction:
    txn = db.scalar(select(Transaction).where(Transaction.id == txn_id, Transaction.user_id == user_id))
    if txn is None:
        raise AuthError("Transaction not found", status_code=404)
    account = db.scalar(select(Account).where(Account.id == txn.account_id))
    if account is None:
        raise AuthError("Account not found", status_code=404)

    is_transfer = txn.txn_type == "transfer"
    sent = payload.model_fields_set
    if payload.splits and txn.txn_type != "expense":
        raise AuthError("Only an expense can be split", status_code=400)

    target = account
    if payload.account_id is not None and payload.account_id != txn.account_id:
        if is_transfer:
            raise AuthError("Delete this transfer and add it again to use other accounts.", status_code=400)
        target = db.scalar(select(Account).where(Account.id == payload.account_id, Account.user_id == user_id))
        if target is None:
            raise AuthError("Account not found", status_code=404)
    if payload.category_id is not None and not db.scalar(
        select(Category.id).where(Category.id == payload.category_id, Category.user_id == user_id)
    ):
        raise AuthError("Category not found", status_code=404)
    if payload.group_id is not None and payload.group_id != txn.group_id:
        if txn.txn_type != "expense" or not user_in_group(db, user_id, payload.group_id):
            raise AuthError("Group not found", status_code=404)

    changes: list[str] = []
    splits = list(db.scalars(select(TransactionSplit).where(TransactionSplit.transaction_id == txn.id)).all())
    covered = sum((covered_amount(s) for s in splits), Decimal("0"))
    before = _account_effect(txn, covered)
    old_amount = Decimal(txn.amount)

    if payload.amount is not None and Decimal(payload.amount) != old_amount:
        changes.append(f"amount {txn.amount}\u2192{payload.amount}")
        txn.amount = Decimal(payload.amount)
    if target is not account:
        changes.append(f"account {account.name}\u2192{target.name}")
        txn.account_id = target.id

    for field in ("note", "merchant", "tags", "receipt_url", "occurred_on", "category_id", "group_id"):
        new_val = getattr(payload, field)
        if field not in sent or (new_val is None and field not in {"category_id", "group_id"}):
            continue
        if isinstance(new_val, str):
            new_val = new_val.strip() or None
        if (getattr(txn, field) or None) != new_val:
            changes.append(f"{field.removesuffix('_id').replace('_', ' ')} updated")
            setattr(txn, field, new_val)

    lines: list[dict] | None = None
    mode = payload.split_mode
    if payload.splits is not None:
        lines = resolve_splits(user_id, Decimal(txn.amount), mode, payload.splits)
        check_split_people(db, user_id, lines)
    elif splits and Decimal(txn.amount) != old_amount:
        mode = splits[0].share_type
        lines = resized_split(user_id, splits, Decimal(txn.amount))
    if lines is not None and (lines or splits):
        old_lines = sorted((str(s.person_id), Decimal(s.amount), covered_amount(s)) for s in splits)
        db.execute(delete(TransactionSplit).where(TransactionSplit.transaction_id == txn.id))
        covered, owed = add_split_lines(db, user_id, txn, mode, lines, set())
        db.flush()
        sync_split_ious(db, user_id, txn, owed)
        saved = db.scalars(select(TransactionSplit).where(TransactionSplit.transaction_id == txn.id)).all()
        if sorted((str(s.person_id), Decimal(s.amount), covered_amount(s)) for s in saved) != old_lines:
            changes.append("split updated")

    account.balance = Decimal(account.balance) - before
    target.balance = Decimal(target.balance) + _account_effect(txn, covered)
    if is_transfer and txn.transfer_account_id is not None:
        receiver = db.scalar(select(Account).where(Account.id == txn.transfer_account_id))
        if receiver is not None:
            receiver.balance = Decimal(receiver.balance) + Decimal(txn.amount) - old_amount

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
