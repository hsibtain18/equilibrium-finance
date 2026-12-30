"""Wiping data: a user's own, or (for the admin) one user's or the throwaway test accounts."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.ai_usage import AiQueryUsage
from app.models.plan_usage import PlanUsage
from app.models.audit import AppNotification, OfflineDraft, TransactionEdit
from app.models.friend import FriendRequest
from app.models.group import ExpenseGroup, ExpenseGroupMember
from app.models.iou import Iou
from app.models.merchant_memory import MerchantMemory
from app.models.password_reset import PasswordResetCode
from app.models.person import Person
from app.models.refresh_token import RefreshToken
from app.models.settings import Invite, PushSubscription, UserSettings
from app.models.social import SocialAccount
from app.models.statement_import import StatementImport, StatementLayout
from app.models.split import TransactionSplit
from app.models.transaction import Transaction
from app.models.user import User
from app.schemas.admin_data import (
    DataSummary,
    PurgeTestAccountsResult,
    ResetUserResult,
)
from app.services.auth import AuthError
from app.services.data_export import receipt_files
from app.services.gaps import get_or_create_settings
from app.services.sample_data import _purge_user_ledger, populate_sample_data

# Bulk cleanup only ever touches addresses at this domain, so real users can't match.
TEST_DOMAIN = "@example.com"


def _count(db: Session, model, *conditions) -> int:
    return int(db.scalar(select(func.count()).select_from(model).where(*conditions)) or 0)


def summary(db: Session) -> DataSummary:
    return DataSummary(
        users=_count(db, User),
        accounts=_count(db, Account),
        transactions=_count(db, Transaction),
        people=_count(db, Person),
        ious=_count(db, Iou),
        groups=_count(db, ExpenseGroup),
        friend_requests=_count(db, FriendRequest),
        notifications=_count(db, AppNotification),
    )


def _wipe(db: Session, user: User, *, keep_ai_usage: bool = False) -> dict[str, int]:
    """Remove everything the user owns or sent. Caller commits."""
    uid: UUID = user.id
    removed = {
        "accounts": _count(db, Account, Account.user_id == uid),
        "transactions": _count(db, Transaction, Transaction.user_id == uid),
        "people": _count(db, Person, Person.owner_user_id == uid),
        "ious": _count(db, Iou, Iou.owner_user_id == uid),
        "groups": _count(db, ExpenseGroup, ExpenseGroup.created_by == uid),
        "friend_requests": _count(
            db, FriendRequest, (FriendRequest.requester_id == uid) | (FriendRequest.addressee_id == uid)
        ),
        "notifications": _count(db, AppNotification, AppNotification.user_id == uid),
    }

    own_group_ids = db.scalars(select(ExpenseGroup.id).where(ExpenseGroup.created_by == uid)).all()
    if own_group_ids:
        # Other people's expenses posted into this user's groups stay, just no longer in a group.
        db.execute(
            update(Transaction)
            .where(Transaction.group_id.in_(own_group_ids), Transaction.user_id != uid)
            .values(group_id=None)
        )
    own_txn_ids = db.scalars(select(Transaction.id).where(Transaction.user_id == uid)).all()
    if own_txn_ids:
        db.execute(delete(TransactionEdit).where(TransactionEdit.transaction_id.in_(own_txn_ids)))
    db.execute(delete(TransactionEdit).where(TransactionEdit.edited_by == uid))

    _purge_user_ledger(db, uid, sample_only=False)

    # Memberships in other people's groups, and other people's contacts that point at this user.
    # A named member stays in a friend's trip (without the account), so their shares still add up.
    db.execute(
        update(ExpenseGroupMember)
        .where(ExpenseGroupMember.user_id == uid, ExpenseGroupMember.person_id.is_not(None))
        .values(user_id=None)
    )
    db.execute(delete(ExpenseGroupMember).where(ExpenseGroupMember.user_id == uid))
    db.execute(
        update(Person)
        .where(Person.linked_user_id == uid)
        .values(linked_user_id=None, status="name_only")
    )
    db.execute(
        delete(FriendRequest).where((FriendRequest.requester_id == uid) | (FriendRequest.addressee_id == uid))
    )
    db.execute(delete(Invite).where(Invite.owner_user_id == uid))
    db.execute(delete(AppNotification).where(AppNotification.user_id == uid))
    db.execute(delete(OfflineDraft).where(OfflineDraft.user_id == uid))
    db.execute(delete(PushSubscription).where(PushSubscription.user_id == uid))
    db.execute(delete(MerchantMemory).where(MerchantMemory.user_id == uid))
    db.execute(delete(StatementImport).where(StatementImport.user_id == uid))
    db.execute(delete(StatementLayout).where(StatementLayout.user_id == uid))
    if not keep_ai_usage:
        db.execute(delete(AiQueryUsage).where(AiQueryUsage.user_id == uid))
        db.execute(delete(PlanUsage).where(PlanUsage.user_id == uid))

    settings = get_or_create_settings(db, user)
    settings.tutorial_completed = False
    settings.sample_data_active = False
    settings.sample_country_code = None
    return removed


def _delete_login(db: Session, user: User) -> None:
    db.execute(delete(PasswordResetCode).where(PasswordResetCode.user_id == user.id))
    uid = user.id
    db.execute(update(TransactionSplit).where(TransactionSplit.user_id == uid).values(user_id=None))
    db.execute(delete(RefreshToken).where(RefreshToken.user_id == uid))
    db.execute(delete(SocialAccount).where(SocialAccount.user_id == uid))
    db.execute(delete(UserSettings).where(UserSettings.user_id == uid))
    db.execute(delete(User).where(User.id == uid))


def _remove(files: list[Path]) -> None:
    """Receipt images go only after the database change has been saved."""
    for file in files:
        file.unlink(missing_ok=True)


def clear_own_data(db: Session, user: User) -> None:
    receipts = receipt_files(db, user.id)
    # Usage counts are kept so clearing data cannot be used to reset a limit.
    _wipe(db, user, keep_ai_usage=True)
    db.commit()
    _remove(receipts)


def delete_own_account(db: Session, user: User) -> None:
    receipts = receipt_files(db, user.id)
    _wipe(db, user)
    _delete_login(db, user)
    db.commit()
    _remove(receipts)


def reset_user(db: Session, email: str, *, delete_account: bool, reload_sample: bool) -> ResetUserResult:
    user = db.scalar(select(User).where(func.lower(User.email) == email.strip().lower()))
    if user is None:
        raise AuthError("User not found", status_code=404)
    receipts = receipt_files(db, user.id)
    removed = _wipe(db, user)
    if delete_account:
        _delete_login(db, user)
    db.commit()
    _remove(receipts)
    reloaded = False
    if reload_sample and not delete_account:
        populate_sample_data(db, user, None)
        reloaded = True
    return ResetUserResult(
        email=email.strip().lower(),
        removed=removed,
        account_deleted=delete_account,
        sample_reloaded=reloaded,
    )


def set_plan(db: Session, email: str, plan: str) -> None:
    user = db.scalar(select(User).where(func.lower(User.email) == email.strip().lower()))
    if user is None:
        raise AuthError("User not found", status_code=404)
    user.plan = plan
    db.commit()


def purge_test_accounts(db: Session, prefix: str, *, dry_run: bool) -> PurgeTestAccountsResult:
    users = db.scalars(
        select(User)
        .where(func.lower(User.email).like(f"{prefix}%{TEST_DOMAIN}"))
        .order_by(User.email)
    ).all()
    emails = [u.email for u in users]
    deleted = 0
    if not dry_run:
        for user in users:
            _wipe(db, user)
            _delete_login(db, user)
            deleted += 1
        db.commit()
    return PurgeTestAccountsResult(dry_run=dry_run, matched=len(emails), emails=emails, deleted=deleted)
