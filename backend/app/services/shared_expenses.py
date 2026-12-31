"""Tell the other people involved when someone adds a shared expense.

Who is told:
  * every other member of the group the expense was added to (they can see it in the group), and
  * friends the expense is split with, but only if that friendship is mutual (they accepted you).
Everyone else (name-only contacts, people who never accepted) is not messaged.
They get an in-app notification, an email and, if their phone is registered, a phone alert.
"""

from __future__ import annotations

import logging
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.audit import AppNotification
from app.models.group import ExpenseGroup, ExpenseGroupMember
from app.models.person import Person
from app.models.transaction import Transaction
from app.models.user import User
from app.services import mailer, push
from app.services.friends import _friend_person, display_name_for

logger = logging.getLogger("equilibrium.shared_expenses")


def _money(value: Decimal, currency: str = "PKR") -> str:
    value = Decimal(value)
    return f"{currency} {value:,.0f}" if value == value.to_integral_value() else f"{currency} {value:,.2f}"


def notify_shared_expense(
    db: Session,
    adder_id: UUID,
    txn: Transaction,
    split_lines: list[dict],
) -> int:
    """Create in-app notifications (+ background emails). Returns how many people were told."""
    try:
        adder = db.get(User, adder_id)
        if adder is None:
            return 0

        shares: dict[UUID, Decimal] = {}
        for line in split_lines:
            if line.get("is_self") or not line.get("person_id"):
                continue
            person = db.get(Person, line["person_id"])
            if person is None or person.owner_user_id != adder_id or person.linked_user_id is None:
                continue
            shares[person.linked_user_id] = shares.get(person.linked_user_id, Decimal("0")) + Decimal(line["amount"])

        recipients: dict[UUID, Decimal | None] = {}
        history_path: dict[UUID, str] = {}
        group: ExpenseGroup | None = None
        if txn.group_id:
            group = db.get(ExpenseGroup, txn.group_id)
            member_ids = set(
                db.scalars(
                    select(ExpenseGroupMember.user_id).where(
                        ExpenseGroupMember.group_id == txn.group_id, ExpenseGroupMember.user_id.is_not(None)
                    )
                ).all()
            )
            if group:
                member_ids.add(group.created_by)
            for uid in member_ids:
                recipients[uid] = None

        for uid, share in shares.items():
            recipient = db.get(User, uid)
            if recipient is None:
                continue
            mine = _friend_person(db, uid, adder)
            if uid in recipients or mine:
                recipients[uid] = share
            if mine:
                mine.is_archived = False
                history_path[uid] = f"/friends/{mine.id}"

        recipients.pop(adder_id, None)
        if not recipients:
            return 0

        adder_name = display_name_for(db, adder)
        label = (txn.merchant or txn.note or "an expense").strip()
        where = f" in {group.name}" if group else ""
        emails: list[mailer.Outgoing] = []
        alerts: list[tuple[UUID, Decimal | None, str]] = []
        for uid, share in recipients.items():
            recipient = db.get(User, uid)
            if recipient is None or not recipient.is_active:
                continue
            body = f"{adder_name} added \u201c{label}\u201d for {_money(txn.amount, txn.currency_code)}{where}."
            if share is not None:
                body += f" Your share: {_money(share, txn.currency_code)}."
            db.add(
                AppNotification(
                    user_id=uid,
                    title=f"{adder_name} added a shared expense",
                    body=body,
                    kind="shared_expense",
                )
            )
            path = history_path.get(uid) or (f"/groups/{txn.group_id}" if group else "/friends")
            alerts.append((uid, share, path))
            text, html_body = mailer.render_email(
                f"{adder_name} added a shared expense",
                [body],
                cta_label="Open in USplit",
                cta_url=mailer.app_url(path),
            )
            emails.append(
                mailer.Outgoing(recipient.email, f"{adder_name} added \u201c{label}\u201d{where}", text, html_body)
            )
        db.commit()
        for message in emails:
            mailer.send_email_background(message)
        for uid, share, path in alerts:
            push.notify_phone(
                db,
                uid,
                push.shared_expense(
                    adder_name,
                    label,
                    _money(txn.amount, txn.currency_code),
                    group=group.name if group else None,
                    share=None if share is None else _money(share, txn.currency_code),
                ),
                path,
            )
        return len(emails)
    except Exception:  # noqa: BLE001 - the expense is already saved; alerts are best-effort
        db.rollback()
        logger.exception("Could not notify participants for transaction %s", txn.id)
        return 0
