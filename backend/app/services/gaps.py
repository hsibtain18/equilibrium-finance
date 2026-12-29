from __future__ import annotations

import secrets
import uuid
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.audit import AppNotification
from app.models.group import ExpenseGroup, ExpenseGroupMember
from app.models.iou import Iou
from app.models.person import Person
from app.models.settings import Invite, PushSubscription, UserSettings
from app.models.split import TransactionSplit, covered_amount
from app.models.transaction import Transaction
from app.models.user import User
from app.schemas.ledger import TransactionPublic
from app.schemas.v1_extra import (
    GroupBalancePublic,
    GroupDetailPublic,
    GroupMemberPublic,
    GroupPool,
    GroupPoolMember,
    InvitePublic,
    SettingsPublic,
    SettingsUpdate,
)
from app.services import mailer
from app.services.auth import AuthError
from app.services.friends import display_name_for
from app.services.ledger import to_transaction_public
from app.services.shared_view import attach_split_people, friend_avatars, is_split_with
from app.services.v1_features import _user_in_group

UPLOAD_DIR = Path(__file__).resolve().parents[2] / "uploads" / "receipts"


def get_transaction(db: Session, user_id: UUID, txn_id: UUID) -> TransactionPublic:
    txn = viewable_transaction(db, user_id, txn_id)
    item = to_transaction_public(db, txn)
    if txn.user_id == user_id:
        attach_split_people(db, user_id, [item])
        return item
    owner = db.get(User, txn.user_id)
    item.can_edit = False
    item.account_name = None  # which account they used is their business
    item.added_by = display_name_for(db, owner) if owner else "A friend"
    return item


def viewable_transaction(db: Session, user_id: UUID, txn_id: UUID) -> Transaction:
    """Your own transactions, plus expenses friends or trip members shared with you."""
    txn = db.get(Transaction, txn_id)
    if txn is None or not _can_view(db, user_id, txn):
        raise AuthError("Transaction not found", status_code=404)
    return txn


def _can_view(db: Session, user_id: UUID, txn: Transaction) -> bool:
    if txn.user_id == user_id or (txn.group_id and _user_in_group(db, user_id, txn.group_id)):
        return True
    return is_split_with(db, user_id, txn)


def save_receipt(db: Session, user_id: UUID, txn_id: UUID, filename: str, data: bytes) -> TransactionPublic:
    txn = db.scalar(select(Transaction).where(Transaction.id == txn_id, Transaction.user_id == user_id))
    if txn is None:
        raise AuthError("Transaction not found", status_code=404)
    if len(data) > 5_000_000:
        raise AuthError("Receipt too large (max 5MB)", status_code=400)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    ext = Path(filename).suffix.lower() or ".bin"
    if ext not in {".png", ".jpg", ".jpeg", ".webp", ".pdf", ".bin"}:
        ext = ".bin"
    stored = f"{txn_id}_{uuid.uuid4().hex}{ext}"
    path = UPLOAD_DIR / stored
    path.write_bytes(data)
    txn.receipt_url = f"/api/v1/receipts/{stored}"
    db.commit()
    db.refresh(txn)
    return to_transaction_public(db, txn)


def can_view_receipt(db: Session, user_id: UUID, filename: str) -> bool:
    """The owner of the expense, and the people it is shared with, may see its receipt."""
    try:
        txn_id = UUID(filename.split("_", 1)[0])  # names start with the transaction they belong to
    except ValueError:
        return False
    txn = db.get(Transaction, txn_id)
    return txn is not None and _can_view(db, user_id, txn)


def get_or_create_settings(db: Session, user: User) -> UserSettings:
    row = db.scalar(select(UserSettings).where(UserSettings.user_id == user.id))
    if row is None:
        row = UserSettings(user_id=user.id, display_name=user.full_name)
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def settings_public(db: Session, user: User) -> SettingsPublic:
    row = get_or_create_settings(db, user)
    return SettingsPublic(
        hide_balances=row.hide_balances,
        display_name=row.display_name or user.full_name,
        phone=row.phone,
        city=row.city,
        email=user.email,
    )


def update_settings(db: Session, user: User, payload: SettingsUpdate) -> SettingsPublic:
    row = get_or_create_settings(db, user)
    if payload.hide_balances is not None:
        row.hide_balances = payload.hide_balances
    if payload.display_name is not None:
        row.display_name = payload.display_name.strip() or None
        user.full_name = row.display_name
        from app.api.deps import forget_cached_user  # local import: deps sits above services

        forget_cached_user(user.id)
    if payload.phone is not None:
        row.phone = payload.phone.strip() or None
    if payload.city is not None:
        row.city = payload.city.strip() or None
    db.commit()
    db.refresh(row)
    return settings_public(db, user)


def queue_invite(db: Session, user_id: UUID, person_id: UUID) -> InvitePublic:
    person = db.scalar(
        select(Person).where(Person.id == person_id, Person.owner_user_id == user_id)
    )
    if person is None:
        raise AuthError("Person not found", status_code=404)
    if not person.email and not person.phone:
        raise AuthError("Person needs email or phone to invite", status_code=400)
    channel = "email" if person.email else "phone"
    target = person.email or person.phone or ""
    invite = Invite(
        owner_user_id=user_id,
        person_id=person.id,
        channel=channel,
        target=target,
        token=secrets.token_urlsafe(24),
        status="queued",
    )
    if person.status != "on_app":
        person.status = "invited"
    db.add(invite)
    db.flush()

    pending_email = None
    if channel == "email":
        inviter = db.get(User, user_id)
        inviter_name = display_name_for(db, inviter) if inviter else "A friend"
        link = mailer.open_in_app(f"auth/register?email={quote(target)}&invite={invite.token}")
        text, html_body = mailer.render_email(
            f"{inviter_name} invited you to USplit",
            [
                f"{inviter_name} wants to split expenses and track IOUs with you on USplit.",
                "Create a free account with this email address to connect.",
            ],
            cta_label="Join USplit",
            cta_url=link,
            plain=True,
        )
        pending_email = mailer.Outgoing(
            target, f"{inviter_name} invited you to USplit", text, html_body
        )
    db.commit()

    if pending_email is not None:
        invite.status = mailer.send_email(pending_email)
        body = {
            mailer.SENT: f"Invitation emailed to {person.display_name} ({target}).",
            mailer.FAILED: f"Invitation for {person.display_name} saved, but the email to {target} failed.",
            mailer.NOT_CONFIGURED: (
                f"Invitation for {person.display_name} saved, but this server has no email set up (SMTP)."
            ),
        }[invite.status]
    else:
        body = f"Invite for {person.display_name} saved. SMS isn't available, so share the app with {target} yourself."
    db.add(
        AppNotification(
            user_id=user_id,
            title="Invitation sent" if invite.status == mailer.SENT else "Invitation not delivered",
            body=body,
            kind="invite",
        )
    )
    db.commit()
    db.refresh(invite)
    item = InvitePublic.model_validate(invite)
    item.person_name = person.display_name
    return item


def list_invites(db: Session, user_id: UUID) -> list[InvitePublic]:
    rows = db.execute(
        select(Invite, Person.display_name)
        .join(Person, Person.id == Invite.person_id)
        .where(Invite.owner_user_id == user_id)
        .order_by(Invite.created_at.desc())
    ).all()
    items: list[InvitePublic] = []
    for invite, name in rows:
        item = InvitePublic.model_validate(invite)
        item.person_name = name
        items.append(item)
    return items


def register_push(
    db: Session, user_id: UUID, endpoint: str, *, keys_json: str | None = None, enabled: bool = True
) -> AppNotification:
    existing = db.scalar(
        select(PushSubscription).where(
            PushSubscription.user_id == user_id, PushSubscription.endpoint == endpoint
        )
    )
    if existing:
        existing.enabled = enabled
        existing.keys_json = keys_json
    else:
        db.add(
            PushSubscription(
                user_id=user_id, endpoint=endpoint, keys_json=keys_json, enabled=enabled
            )
        )
    note = AppNotification(
        user_id=user_id,
        title="Push subscription saved",
        body=f"Endpoint registered: {endpoint[:80]}",
        kind="push",
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    return note


def group_detail(db: Session, user_id: UUID, group_id: UUID) -> GroupDetailPublic:
    if not _user_in_group(db, user_id, group_id):
        raise AuthError("Group not found", status_code=404)
    group = db.scalar(select(ExpenseGroup).where(ExpenseGroup.id == group_id))
    if group is None:
        raise AuthError("Group not found", status_code=404)

    members_rows = db.scalars(
        select(ExpenseGroupMember).where(ExpenseGroupMember.group_id == group_id)
    ).all()
    # Photos of your friends and of whoever the trip's creator is friends with.
    photos = friend_avatars(db, group.created_by) | friend_avatars(db, user_id)
    members: list[GroupMemberPublic] = []
    for m in members_rows:
        name = None
        if m.person_id:
            name = db.scalar(select(Person.display_name).where(Person.id == m.person_id))
        elif m.user_id:
            name = db.scalar(select(User.full_name).where(User.id == m.user_id)) or "Member"
        members.append(
            GroupMemberPublic(
                id=m.id,
                role=m.role,
                user_id=m.user_id,
                person_id=m.person_id,
                display_name=name,
                avatar_url=photos.get(m.user_id),
            )
        )

    txn_rows = db.scalars(
        select(Transaction)
        .where(Transaction.group_id == group_id)
        .order_by(Transaction.occurred_on.desc(), Transaction.created_at.desc())
    ).all()
    expenses = [to_transaction_public(db, t) for t in txn_rows]
    for item, txn in zip(expenses, txn_rows, strict=True):
        if txn.user_id != user_id:
            item.can_edit = False
            item.account_name = None

    pool = _group_pool(db, user_id, members, txn_rows)
    for pool_member in pool.members:
        pool_member.avatar_url = photos.get(pool_member.user_id)
    # One line per real person: what they paid minus their share (positive = they are owed).
    balances = [
        GroupBalancePublic(
            person_id=m.person_id,
            user_id=m.user_id,
            display_name=m.display_name,
            avatar_url=m.avatar_url,
            net_amount=m.paid - m.share,
        )
        for m in pool.members
        if m.paid != m.share
    ]

    return GroupDetailPublic(
        id=group.id,
        name=group.name,
        group_type=group.group_type,
        status=group.status,
        members=members,
        expenses=expenses,
        balances=balances,
        pool=pool,
        created_at=group.created_at,
    )


def _group_pool(
    db: Session, user_id: UUID, members: list[GroupMemberPublic], txn_rows: list[Transaction]
) -> GroupPool:
    """Trip totals: what was spent, and each member's share of it versus what they paid."""
    zero = Decimal("0")
    rows: dict[str, GroupPoolMember] = {}

    def row(*, uid: UUID | None = None, person_id: UUID | None = None, name: str | None = None) -> GroupPoolMember:
        # A friend with an account is one person, whether a line names their user or anyone's contact for them.
        if person_id and not uid:
            contact = db.get(Person, person_id)
            if contact is not None:
                uid = contact.linked_user_id
                name = name or contact.display_name
        key = f"user:{uid}" if uid else f"person:{person_id}"
        if key not in rows:
            if uid == user_id:
                name = "You"
            elif not name and uid:
                name = db.scalar(select(User.full_name).where(User.id == uid))
            rows[key] = GroupPoolMember(
                person_id=person_id, user_id=uid, display_name=name or "Member", share=zero, paid=zero
            )
        elif person_id and rows[key].person_id is None:
            rows[key].person_id = person_id
        return rows[key]

    for m in members:
        if m.user_id or m.person_id:
            row(uid=m.user_id, person_id=m.person_id, name=m.display_name)

    total = zero
    expense_rows = [t for t in txn_rows if t.txn_type == "expense"]
    for txn in expense_rows:
        amount = Decimal(txn.amount)
        total += amount
        payer = row(uid=txn.user_id)
        payer.paid += amount

        splits = db.scalars(select(TransactionSplit).where(TransactionSplit.transaction_id == txn.id)).all()
        if not splits:
            payer.share += amount
            continue
        for s in splits:
            if s.person_id:
                member = row(person_id=s.person_id)
                member.share += Decimal(s.amount)
                cash = covered_amount(s)
                if cash:
                    # Friends without an account can still pay: cash they handed over counts as paid.
                    member.paid += cash
                    payer.paid -= cash
            elif s.user_id and s.user_id != txn.user_id:
                row(uid=s.user_id).share += Decimal(s.amount)
            else:
                payer.share += Decimal(s.amount)

    mine = rows.get(f"user:{user_id}")
    count = len(rows) or 1
    return GroupPool(
        total_spent=total,
        expense_count=len(expense_rows),
        average_per_member=(total / count).quantize(Decimal("0.01")),
        your_share=mine.share if mine else zero,
        you_paid=mine.paid if mine else zero,
        members=sorted(rows.values(), key=lambda r: (r.display_name != "You", -r.share)),
    )


def settle_group(db: Session, user_id: UUID, group_id: UUID, note: str | None) -> GroupDetailPublic:
    detail = group_detail(db, user_id, group_id)
    # Expenses the user posted already created IOUs for each person's share. Settling only adds an
    # IOU for whatever those don't cover, so a trip is never counted twice.
    own_txn_ids = db.scalars(
        select(Transaction.id).where(Transaction.group_id == group_id, Transaction.user_id == user_id)
    ).all()
    mine: dict[UUID, Decimal] = {}
    if own_txn_ids:
        for line in db.scalars(select(TransactionSplit).where(TransactionSplit.transaction_id.in_(own_txn_ids))):
            if line.person_id and line.user_id != user_id:
                mine[line.person_id] = mine.get(line.person_id, Decimal("0")) + (
                    Decimal(line.amount) - covered_amount(line)
                )
    for person_id, owed in mine.items():
        if owed > 0:
            is_mine = db.scalar(
                select(Person.id).where(Person.id == person_id, Person.owner_user_id == user_id)
            )
            if is_mine is None:
                continue
            tracked = Decimal("0")
            if own_txn_ids:
                tracked = Decimal(
                    db.scalar(
                        select(func.coalesce(func.sum(Iou.amount), 0)).where(
                            Iou.owner_user_id == user_id,
                            Iou.person_id == person_id,
                            Iou.direction == "they_owe",
                            Iou.transaction_id.in_(own_txn_ids),
                        )
                    )
                )
            amount = owed - tracked
            if amount <= 0:
                continue
            existing = db.scalar(
                select(func.count()).select_from(Iou).where(
                    Iou.owner_user_id == user_id,
                    Iou.person_id == person_id,
                    Iou.note == (note or f"Trip settle {detail.name}"),
                )
            )
            if existing:
                continue
            db.add(
                Iou(
                    owner_user_id=user_id,
                    person_id=person_id,
                    direction="they_owe",
                    amount=amount,
                    remaining_amount=amount,
                    note=note or f"Trip settle {detail.name}",
                    status="open",
                )
            )
    group = db.scalar(select(ExpenseGroup).where(ExpenseGroup.id == group_id))
    if group:
        group.status = "settled"
    db.add(
        AppNotification(
            user_id=user_id,
            title="Trip settled",
            body=f"{detail.name} marked settled; IOUs created from balances",
            kind="trip",
        )
    )
    db.commit()
    return group_detail(db, user_id, group_id)
