"""Who owes what on one expense: the split lines and the IOUs behind them."""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.countries import format_money
from app.models.audit import AppNotification
from app.models.iou import Iou
from app.models.person import Person
from app.models.split import TransactionSplit, covered_amount
from app.models.transaction import Transaction
from app.schemas.v1_extra import SplitLine
from app.services.auth import AuthError
from app.services.profile import user_currency


def resolve_splits(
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


def check_split_people(db: Session, user_id: UUID, lines: list[dict]) -> None:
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


def add_split_lines(
    db: Session, user_id: UUID, txn: Transaction, mode: str, lines: list[dict], payer_ids: set[UUID]
) -> tuple[Decimal, dict[UUID, Decimal]]:
    """Save the lines. Returns the cash friends put in, and what each friend owes (negative: you owe them)."""
    covered = Decimal("0")
    owed: dict[UUID, Decimal] = {}
    for line in lines:
        is_self = line["is_self"]
        share = Decimal(line["amount"])
        co_payer = not is_self and (line["person_id"] in payer_ids or bool(line.get("is_payer")))
        # A co-payer paid their share unless they told us how much they actually handed over.
        paid = None
        if co_payer:
            paid = line["paid_amount"] if line.get("paid_amount") is not None else share
            covered += paid
        db.add(
            TransactionSplit(
                transaction_id=txn.id,
                person_id=None if is_self else line["person_id"],
                user_id=user_id if is_self else line.get("user_id"),
                share_type=mode,
                shares=line["shares"],
                amount=share,
                is_payer=co_payer,
                paid_amount=paid,
            )
        )
        if not is_self and line["person_id"] is not None:
            owed[line["person_id"]] = owed.get(line["person_id"], Decimal("0")) + share - (paid or Decimal("0"))
    if covered > Decimal(txn.amount):
        raise AuthError("Friends can't have paid more than the whole bill.", status_code=400)
    return covered, owed


def ensure_iou_from_split(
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
    currency = user_currency(db, owner_id)
    iou = Iou(
        owner_user_id=owner_id,
        person_id=person_id,
        transaction_id=transaction_id,
        direction=direction,
        amount=amount,
        remaining_amount=amount,
        currency_code=currency,
        note=note or "Split expense",
        status="open",
    )
    db.add(iou)
    body = (
        f"{person.display_name} owes you {format_money(amount, currency)}"
        if direction == "they_owe"
        else f"You owe {person.display_name} {format_money(amount, currency)}"
    )
    db.add(
        AppNotification(
            user_id=owner_id,
            title="IOU created from split",
            body=body,
            kind="iou",
        )
    )


def resized_split(user_id: UUID, splits: list[TransactionSplit], total: Decimal) -> list[dict]:
    """The same split for a new total: equal stays equal, anything else keeps its proportions."""
    by_shares = splits[0].share_type in {"equal", "shares"}
    weights = [Decimal(s.shares) if by_shares else Decimal(s.amount) for s in splits]
    running = Decimal("0")
    lines: list[dict] = []
    for index, (split, weight) in enumerate(zip(splits, weights, strict=True)):
        last = index == len(splits) - 1
        amount = total - running if last else (total * weight / sum(weights)).quantize(Decimal("0.01"))
        running += amount
        lines.append(
            {
                "person_id": split.person_id,
                "user_id": split.user_id,
                "shares": split.shares,
                "amount": amount,
                "is_self": split.person_id is None and split.user_id in (None, user_id),
                "is_payer": split.is_payer,
                "paid_amount": covered_amount(split) if split.is_payer else None,
            }
        )
    return lines


def sync_split_ious(db: Session, user_id: UUID, txn: Transaction, owed: dict[UUID, Decimal]) -> None:
    """Make the IOUs of an edited expense match its new split, keeping payments already recorded."""
    label = txn.note or txn.merchant or "Split expense"
    existing: dict[UUID, list[Iou]] = {}
    for iou in db.scalars(select(Iou).where(Iou.transaction_id == txn.id, Iou.owner_user_id == user_id)).all():
        existing.setdefault(iou.person_id, []).append(iou)

    for person_id in {*existing, *owed}:
        balance = owed.get(person_id, Decimal("0"))
        ious = existing.get(person_id, [])
        paid = [i for i in ious if Decimal(i.amount) > Decimal(i.remaining_amount)]
        if len(paid) > 1:
            raise AuthError("This split has several payments recorded, so it can't be changed.", status_code=409)
        keep = paid[0] if paid else (ious[0] if ious else None)
        for extra in ious:
            if extra is not keep:
                db.delete(extra)
        if keep is None:
            if balance:
                db.add(
                    Iou(
                        owner_user_id=user_id,
                        person_id=person_id,
                        transaction_id=txn.id,
                        direction="they_owe" if balance > 0 else "i_owe",
                        amount=abs(balance),
                        remaining_amount=abs(balance),
                        currency_code=txn.currency_code,
                        note=label,
                        status="open",
                    )
                )
            continue
        settled = Decimal(keep.amount) - Decimal(keep.remaining_amount)
        if settled:
            due = balance if keep.direction == "they_owe" else -balance
            if due < settled:
                name = db.scalar(select(Person.display_name).where(Person.id == person_id)) or "This friend"
                raise AuthError(
                    f"A payment of {settled:,.2f} with {name} is already recorded for this expense, "
                    "so their part can't be lower than that.",
                    status_code=409,
                )
        elif not balance:
            db.delete(keep)
            continue
        else:
            keep.direction = "they_owe" if balance > 0 else "i_owe"
        keep.amount = abs(balance)
        keep.remaining_amount = abs(balance) - settled
        keep.status = "open" if keep.remaining_amount > 0 else "settled"
        keep.note = label
