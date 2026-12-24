"""Everything a user has stored, as one ZIP: a CSV per kind of record, a JSON copy and receipts."""

from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from uuid import UUID

from sqlalchemy import inspect as sa_inspect
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.audit import AppNotification, TransactionEdit
from app.models.budget import Budget, SavingsGoal
from app.models.category import Category
from app.models.friend import FriendRequest
from app.models.group import ExpenseGroup, ExpenseGroupMember
from app.models.iou import Iou, IouSettlement
from app.models.merchant_memory import MerchantMemory
from app.models.person import Person
from app.models.recurring import RecurringRule
from app.models.settings import Invite, PushSubscription, UserSettings
from app.models.social import SocialAccount
from app.models.split import TransactionSplit
from app.models.transaction import Transaction
from app.models.user import User
from app.services.gaps import UPLOAD_DIR

# Columns that would let someone sign in or act as the user never leave the server.
_SECRET = re.compile(r"password|token|secret|hash|keys", re.IGNORECASE)


def receipt_files(db: Session, user_id: UUID) -> list[Path]:
    rows = db.execute(
        select(Transaction.id, Transaction.receipt_url).where(
            Transaction.user_id == user_id, Transaction.receipt_url.is_not(None)
        )
    ).all()
    # receipt_url can be typed in by the app, so only take files that were uploaded to that entry.
    files = [UPLOAD_DIR / Path(url).name for txn_id, url in rows if Path(url).name.startswith(f"{txn_id}_")]
    return [f for f in files if f.is_file()]


def _plain(value):
    if isinstance(value, (UUID, Decimal)):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def _rows(db: Session, model, *conditions) -> list[dict]:
    columns = [a.key for a in sa_inspect(model).column_attrs if not _SECRET.search(a.key)]
    found = db.scalars(select(model).where(*conditions)).all()
    return [{c: _plain(getattr(row, c)) for c in columns} for row in found]


def _named(rows: list[dict], id_column: str, name_column: str, names: dict[str, str]) -> None:
    """Put a readable name beside an id, so the spreadsheets make sense on their own."""
    for row in rows:
        row[name_column] = names.get(row.get(id_column) or "", "")


def collect(db: Session, user: User) -> dict[str, list[dict]]:
    uid = user.id
    own_txns = select(Transaction.id).where(Transaction.user_id == uid)
    own_ious = select(Iou.id).where(Iou.owner_user_id == uid)
    own_groups = select(ExpenseGroup.id).where(ExpenseGroup.created_by == uid)

    data = {
        "profile": _rows(db, User, User.id == uid),
        "settings": _rows(db, UserSettings, UserSettings.user_id == uid),
        "accounts": _rows(db, Account, Account.user_id == uid),
        "categories": _rows(db, Category, Category.user_id == uid),
        "transactions": _rows(db, Transaction, Transaction.user_id == uid),
        "transaction_splits": _rows(db, TransactionSplit, TransactionSplit.transaction_id.in_(own_txns)),
        "transaction_edits": _rows(db, TransactionEdit, TransactionEdit.transaction_id.in_(own_txns)),
        "people": _rows(db, Person, Person.owner_user_id == uid),
        "ious": _rows(db, Iou, Iou.owner_user_id == uid),
        "iou_settlements": _rows(db, IouSettlement, IouSettlement.iou_id.in_(own_ious)),
        "groups": _rows(db, ExpenseGroup, ExpenseGroup.created_by == uid),
        "group_members": _rows(db, ExpenseGroupMember, ExpenseGroupMember.group_id.in_(own_groups)),
        "budgets": _rows(db, Budget, Budget.user_id == uid),
        "savings_goals": _rows(db, SavingsGoal, SavingsGoal.user_id == uid),
        "recurring_payments": _rows(db, RecurringRule, RecurringRule.user_id == uid),
        "friend_requests": _rows(
            db, FriendRequest, or_(FriendRequest.requester_id == uid, FriendRequest.addressee_id == uid)
        ),
        "invites": _rows(db, Invite, Invite.owner_user_id == uid),
        "notifications": _rows(db, AppNotification, AppNotification.user_id == uid),
        "remembered_merchants": _rows(db, MerchantMemory, MerchantMemory.user_id == uid),
        "linked_sign_ins": _rows(db, SocialAccount, SocialAccount.user_id == uid),
        "push_devices": _rows(db, PushSubscription, PushSubscription.user_id == uid),
    }

    accounts = {r["id"]: r["name"] for r in data["accounts"]}
    categories = {
        str(c.id): c.name
        for c in db.scalars(select(Category).where(or_(Category.user_id == uid, Category.user_id.is_(None))))
    }
    people = {r["id"]: r["display_name"] for r in data["people"]}
    _named(data["transactions"], "account_id", "account", accounts)
    _named(data["transactions"], "transfer_account_id", "to_account", accounts)
    _named(data["transactions"], "category_id", "category", categories)
    _named(data["budgets"], "category_id", "category", categories)
    _named(data["transaction_splits"], "person_id", "person", people)
    _named(data["ious"], "person_id", "person", people)
    return data


def _cell(value):
    """A spreadsheet must not run text such as =HYPERLINK(...) typed by someone else."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        try:
            Decimal(value)
        except InvalidOperation:
            return "'" + value
    return value


def _csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows({k: _cell(v) for k, v in row.items()} for row in rows)
    return buf.getvalue()


def build_zip(db: Session, user: User) -> bytes:
    data = collect(db, user)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        document = {"exported_at": datetime.now(UTC).isoformat(), **data}
        archive.writestr("data.json", json.dumps(document, indent=2, ensure_ascii=False, default=str))
        for name, rows in data.items():
            if rows:
                # The byte order mark makes Excel read names in any language correctly.
                archive.writestr(f"{name}.csv", "\ufeff" + _csv(rows))
        for file in receipt_files(db, user.id):
            archive.write(file, f"receipts/{file.name}")
    return out.getvalue()
