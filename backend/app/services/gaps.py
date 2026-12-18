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
from app.services.v1_features import _user_in_group

UPLOAD_DIR = Path(__file__).resolve().parents[2] / "uploads" / "receipts"


def get_transaction(db: Session, user_id: UUID, txn_id: UUID) -> TransactionPublic:
    txn = db.scalar(select(Transaction).where(Transaction.id == txn_id, Transaction.user_id == user_id))
    if txn is None:
        raise AuthError("Transaction not found", status_code=404)
    return to_transaction_public(db, txn)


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
        link = mailer.app_url(f"/auth/register?email={quote(target)}&invite={invite.token}")
        text, html_body = mailer.render_email(
            f"{inviter_name} invited you to Equilibrium Finance",
            [
                f"{inviter_name} wants to split expenses and track IOUs with you on Equilibrium Finance.",
                "Create a free account with this email address to connect.",
            ],
            cta_label="Join Equilibrium Finance",
            cta_url=link,
        )
        pending_email = mailer.Outgoing(
            target, f"{inviter_name} invited you to Equilibrium Finance", text, html_body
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
            )
        )

    txn_rows = db.scalars(
        select(Transaction)
        .where(Transaction.group_id == group_id)
        .order_by(Transaction.occurred_on.desc(), Transaction.created_at.desc())
    ).all()
    expenses = [to_transaction_public(db, t) for t in txn_rows]

    # Net per person from splits on group expenses (positive = they owe the payer/group)
    nets: dict[str, Decimal] = {}
    names: dict[str, str] = {}
    for txn in txn_rows:
        splits = db.scalars(
            select(TransactionSplit).where(TransactionSplit.transaction_id == txn.id)
        ).all()
        if not splits:
            continue
        for s in splits:
            # What is still owed on this line: the share minus any cash the co-payer handed over.
            owed = Decimal(s.amount) - covered_amount(s)
            if owed == 0:
                continue
            if s.user_id == txn.user_id or (s.person_id is None and s.user_id is None):
                key = f"user:{txn.user_id}"
                names[key] = "You" if txn.user_id == user_id else "Member"
                nets[key] = nets.get(key, Decimal("0")) + owed
            elif s.person_id:
                key = f"person:{s.person_id}"
                pname = db.scalar(select(Person.display_name).where(Person.id == s.person_id)) or "Member"
                names[key] = pname
                nets[key] = nets.get(key, Decimal("0")) - owed

    balances = [
        GroupBalancePublic(
            person_id=UUID(k.split(":")[1]) if k.startswith("person:") else None,
            user_id=UUID(k.split(":")[1]) if k.startswith("user:") else None,
            display_name=names[k],
            net_amount=v,
        )
        for k, v in nets.items()
    ]

    return GroupDetailPublic(
        id=group.id,
        name=group.name,
        group_type=group.group_type,
        status=group.status,
        members=members,
        expenses=expenses,
        balances=balances,
        pool=_group_pool(db, user_id, members, txn_rows),
        created_at=group.created_at,
    )


def _group_pool(
    db: Session, user_id: UUID, members: list[GroupMemberPublic], txn_rows: list[Transaction]
) -> GroupPool:
    """Trip totals: what was spent, and each member's share of it versus what they paid."""
    zero = Decimal("0")
    rows: dict[str, GroupPoolMember] = {}

    def row(key: str, name: str, *, person_id: UUID | None = None, uid: UUID | None = None) -> GroupPoolMember:
        if key not in rows:
            rows[key] = GroupPoolMember(person_id=person_id, user_id=uid, display_name=name, share=zero, paid=zero)
        return rows[key]

    for m in members:
        if m.user_id:
            row(f"user:{m.user_id}", "You" if m.user_id == user_id else (m.display_name or "Member"), uid=m.user_id)
        elif m.person_id:
            row(f"person:{m.person_id}", m.display_name or "Member", person_id=m.person_id)

    total = zero
    expense_rows = [t for t in txn_rows if t.txn_type == "expense"]
    for txn in expense_rows:
        amount = Decimal(txn.amount)
        total += amount
        payer = row(f"user:{txn.user_id}", "You" if txn.user_id == user_id else "Member", uid=txn.user_id)
        payer.paid += amount

        splits = db.scalars(select(TransactionSplit).where(TransactionSplit.transaction_id == txn.id)).all()
        if not splits:
            payer.share += amount
            continue
        for s in splits:
            if s.person_id:
                name = db.scalar(select(Person.display_name).where(Person.id == s.person_id)) or "Member"
                member = row(f"person:{s.person_id}", name, person_id=s.person_id)
                member.share += Decimal(s.amount)
                cash = covered_amount(s)
                if cash:
                    # Friends without an account can still pay: cash they handed over counts as paid.
                    member.paid += cash
                    payer.paid -= cash
            elif s.user_id and s.user_id != txn.user_id:
                row(f"user:{s.user_id}", "Member", uid=s.user_id).share += Decimal(s.amount)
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
    for bal in detail.balances:
        if bal.person_id and bal.net_amount < 0:
            is_mine = db.scalar(
                select(Person.id).where(Person.id == bal.person_id, Person.owner_user_id == user_id)
            )
            if is_mine is None:
                continue
            tracked = Decimal("0")
            if own_txn_ids:
                tracked = Decimal(
                    db.scalar(
                        select(func.coalesce(func.sum(Iou.amount), 0)).where(
                            Iou.owner_user_id == user_id,
                            Iou.person_id == bal.person_id,
                            Iou.direction == "they_owe",
                            Iou.transaction_id.in_(own_txn_ids),
                        )
                    )
                )
            amount = abs(Decimal(bal.net_amount)) - tracked
            if amount <= 0:
                continue
            existing = db.scalar(
                select(func.count()).select_from(Iou).where(
                    Iou.owner_user_id == user_id,
                    Iou.person_id == bal.person_id,
                    Iou.note == (note or f"Trip settle {detail.name}"),
                )
            )
            if existing:
                continue
            db.add(
                Iou(
                    owner_user_id=user_id,
                    person_id=bal.person_id,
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
