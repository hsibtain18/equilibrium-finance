"""One friend's history: shared expenses, IOUs and payments, plus repaying across many IOUs at once."""

from __future__ import annotations

import logging
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from app.models.audit import AppNotification
from app.models.iou import Iou, IouSettlement
from app.models.person import Person
from app.models.split import TransactionSplit, covered_amount
from app.models.transaction import Transaction
from app.models.user import User
from app.schemas.person_ledger import HistoryEvent, PersonHistory, PersonSettle, SplitLinePublic
from app.schemas.v1_extra import FriendRecordedDebt, PersonPublic
from app.services import mailer
from app.services.auth import AuthError
from app.services.friends import _friend_person, display_name_for

logger = logging.getLogger("equilibrium.person_ledger")

ZERO = Decimal("0")


def _money(value: Decimal, currency: str = "PKR") -> str:
    value = Decimal(value)
    return f"{currency} {value:,.0f}" if value == value.to_integral_value() else f"{currency} {value:,.2f}"


def _own_person(db: Session, user_id: UUID, person_id: UUID) -> Person:
    person = db.scalar(select(Person).where(Person.id == person_id, Person.owner_user_id == user_id))
    if person is None:
        raise AuthError("Person not found", status_code=404)
    return person


def person_history(db: Session, user: User, person_id: UUID) -> PersonHistory:
    person = _own_person(db, user.id, person_id)
    ious = db.scalars(
        select(Iou).where(Iou.owner_user_id == user.id, Iou.person_id == person.id).order_by(Iou.created_at.desc())
    ).all()

    events: list[HistoryEvent] = []
    owed_to_me = owed_by_me = ZERO
    open_count = 0
    iou_by_id = {i.id: i for i in ious}
    for iou in ious:
        is_open = iou.status == "open"
        if is_open:
            open_count += 1
            if iou.direction == "they_owe":
                owed_to_me += Decimal(iou.remaining_amount)
            else:
                owed_by_me += Decimal(iou.remaining_amount)
        events.append(
            HistoryEvent(
                kind="split" if iou.transaction_id else "iou",
                at=iou.created_at,
                title=iou.note or ("Split expense" if iou.transaction_id else "IOU"),
                detail="Shared expense" if iou.transaction_id else "Recorded by hand",
                amount=Decimal(iou.amount),
                direction=iou.direction,
                transaction_id=iou.transaction_id,
                iou_id=iou.id,
                remaining=Decimal(iou.remaining_amount),
                status=iou.status,
            )
        )

    if iou_by_id:
        for settlement in db.scalars(
            select(IouSettlement).where(IouSettlement.iou_id.in_(list(iou_by_id))).order_by(IouSettlement.created_at.desc())
        ).all():
            iou = iou_by_id[settlement.iou_id]
            events.append(
                HistoryEvent(
                    kind="settlement",
                    at=settlement.created_at,
                    title="Payment received" if iou.direction == "they_owe" else "You paid",
                    detail=settlement.note or iou.note,
                    amount=Decimal(settlement.amount),
                    direction=iou.direction,
                    transaction_id=iou.transaction_id,
                    iou_id=iou.id,
                )
            )

    they_recorded = ZERO
    if person.linked_user_id:
        theirs = _friend_person(db, person.linked_user_id, user)
        if theirs is not None:
            friend_name = person.display_name
            rows = db.execute(
                select(TransactionSplit, Transaction)
                .join(Transaction, Transaction.id == TransactionSplit.transaction_id)
                .where(Transaction.user_id == person.linked_user_id, TransactionSplit.person_id == theirs.id)
                .order_by(Transaction.created_at.desc())
                .limit(100)
            ).all()
            for split, txn in rows:
                events.append(
                    HistoryEvent(
                        kind="shared_by_them",
                        at=txn.created_at,
                        title=txn.note or txn.merchant or "Shared expense",
                        detail=f"{friend_name} added this ({_money(txn.amount, txn.currency_code)} total)",
                        amount=Decimal(split.amount),
                        direction="i_owe",
                    )
                )
            for iou in db.scalars(
                select(Iou).where(
                    Iou.owner_user_id == person.linked_user_id,
                    Iou.person_id == theirs.id,
                    Iou.direction == "they_owe",
                    Iou.status == "open",
                )
            ).all():
                they_recorded += Decimal(iou.remaining_amount)

    events.sort(key=lambda e: e.at, reverse=True)
    return PersonHistory(
        person=PersonPublic.model_validate(person),
        they_owe=owed_to_me,
        i_owe=owed_by_me,
        net=owed_to_me - owed_by_me,
        open_count=open_count,
        they_recorded=they_recorded,
        events=events,
    )


def friend_recorded_debts(db: Session, user: User) -> list[FriendRecordedDebt]:
    """Open debts friends on the app recorded against this user, less what the user recorded themselves."""
    mine, theirs = aliased(Person), aliased(Person)
    rows = db.execute(
        select(mine.id, mine.display_name, func.sum(Iou.remaining_amount))
        .join(theirs, (theirs.owner_user_id == mine.linked_user_id) & (theirs.linked_user_id == user.id))
        .join(Iou, (Iou.person_id == theirs.id) & (Iou.owner_user_id == theirs.owner_user_id))
        .where(
            mine.owner_user_id == user.id,
            mine.status == "on_app",
            theirs.status == "on_app",
            Iou.direction == "they_owe",
            Iou.status == "open",
        )
        .group_by(mine.id, mine.display_name)
        .order_by(mine.display_name)
    ).all()
    own: dict[UUID, Decimal] = {
        person_id: Decimal(total)
        for person_id, total in db.execute(
            select(Iou.person_id, func.sum(Iou.remaining_amount))
            .where(Iou.owner_user_id == user.id, Iou.direction == "i_owe", Iou.status == "open")
            .group_by(Iou.person_id)
        ).all()
    }
    debts = []
    for person_id, name, total in rows:
        extra = Decimal(total) - own.get(person_id, ZERO)
        if extra > 0:
            debts.append(
                FriendRecordedDebt(
                    person_id=person_id, person_name=name, amount=extra, currency_code=user.currency_code
                )
            )
    return debts


def notify_counterpart(db: Session, me: User, person: Person, amount: Decimal, direction: str) -> None:
    """Tell a friend who is on the app that a payment between you was recorded. Best effort."""
    if person.linked_user_id is None:
        return
    try:
        other = db.get(User, person.linked_user_id)
        if other is None or not other.is_active:
            return
        my_name = display_name_for(db, me)
        if direction == "they_owe":
            body = f"{my_name} recorded that you paid {_money(amount, me.currency_code)}."
            title = f"{my_name} recorded your payment"
        else:
            body = f"{my_name} recorded that they paid you {_money(amount, me.currency_code)}."
            title = f"{my_name} paid you"
        db.add(AppNotification(user_id=other.id, title=title, body=body, kind="iou"))
        mine = _friend_person(db, other.id, me)
        text, html_body = mailer.render_email(
            title,
            [body],
            cta_label="See your history together",
            cta_url=mailer.app_url(f"/friends/{mine.id}" if mine else "/friends"),
        )
        db.commit()
        mailer.send_email_background(mailer.Outgoing(other.email, title, text, html_body))
    except Exception:  # noqa: BLE001 - the payment is already saved
        db.rollback()
        logger.exception("Could not notify friend about payment")


def settle_with_person(db: Session, user: User, person_id: UUID, payload: PersonSettle) -> PersonHistory:
    """Pay off (or collect) a friend across all their open IOUs, oldest first."""
    person = _own_person(db, user.id, person_id)
    amount = Decimal(payload.amount)
    ious = db.scalars(
        select(Iou)
        .where(
            Iou.owner_user_id == user.id,
            Iou.person_id == person.id,
            Iou.direction == payload.direction,
            Iou.status == "open",
        )
        .order_by(Iou.created_at.asc())
    ).all()
    total_open = sum((Decimal(i.remaining_amount) for i in ious), ZERO)
    if total_open <= 0:
        raise AuthError("Nothing is open with this person", status_code=400)
    if amount > total_open:
        raise AuthError(f"Only {_money(total_open, user.currency_code)} is open. Enter that or less.", status_code=400)

    left = amount
    for iou in ious:
        if left <= 0:
            break
        part = min(left, Decimal(iou.remaining_amount))
        iou.remaining_amount = Decimal(iou.remaining_amount) - part
        db.add(IouSettlement(iou_id=iou.id, amount=part, note=payload.note))
        if iou.remaining_amount == 0:
            iou.status = "settled"
        left -= part

    verb = "Received" if payload.direction == "they_owe" else "Paid"
    db.add(
        AppNotification(
            user_id=user.id,
            title="Payment recorded",
            body=f"{verb} {_money(amount, user.currency_code)} with {person.display_name}; {_money(total_open - amount, user.currency_code)} still open.",
            kind="iou",
        )
    )
    db.commit()
    notify_counterpart(db, user, person, amount, payload.direction)
    return person_history(db, user, person_id)


def transaction_split_lines(db: Session, user: User, txn_id: UUID) -> list[SplitLinePublic]:
    txn = db.scalar(select(Transaction).where(Transaction.id == txn_id, Transaction.user_id == user.id))
    if txn is None:
        raise AuthError("Transaction not found", status_code=404)
    splits = db.scalars(select(TransactionSplit).where(TransactionSplit.transaction_id == txn.id)).all()
    if not splits:
        return []
    ious = db.scalars(select(Iou).where(Iou.transaction_id == txn.id)).all()
    iou_by_person: dict[UUID, list[Iou]] = {}
    for iou in ious:
        iou_by_person.setdefault(iou.person_id, []).append(iou)
    names = {
        p.id: p.display_name
        for p in db.scalars(select(Person).where(Person.id.in_([s.person_id for s in splits if s.person_id]))).all()
    }
    lines: list[SplitLinePublic] = []
    for split in splits:
        is_you = split.person_id is None
        share = Decimal(split.amount)
        paid = covered_amount(split)
        remaining = ZERO
        direction = None
        status = "none"
        for iou in iou_by_person.get(split.person_id, []) if split.person_id else []:
            direction = iou.direction
            remaining += Decimal(iou.remaining_amount)
            status = "open" if iou.status == "open" or status == "open" else "settled"
        lines.append(
            SplitLinePublic(
                person_id=split.person_id,
                name="You" if is_you else names.get(split.person_id, "Friend"),
                is_you=is_you,
                amount=share,
                paid=paid,
                owes=max(share - paid, ZERO),
                iou_status=status,
                iou_remaining=remaining,
                iou_direction=direction,
            )
        )
    lines.sort(key=lambda line: (not line.is_you, line.name.lower()))
    return lines
