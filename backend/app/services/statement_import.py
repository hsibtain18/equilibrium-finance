"""Bank statement import: suggest merchants, categories and duplicates, then save or undo a whole file."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.audit import TransactionEdit
from app.models.category import Category
from app.models.iou import Iou
from app.models.merchant_memory import MerchantMemory
from app.models.split import TransactionSplit
from app.models.statement_import import StatementImport, StatementLayout
from app.models.transaction import Transaction
from app.models.user import User
from app.schemas.statement_import import (
    StatementColumn,
    StatementImportCreate,
    StatementImportUndone,
    StatementPreview,
    StatementRow,
)
from app.services.ai_text import merchant_key
from app.services.auth import AuthError
from app.services.budget_alerts import check_budget_alert
from app.services.merchants import _DIRECTORY_INDEX, CATEGORY_SYNONYMS
from app.services.statement_files import open_statement
from app.services.statement_parser import ROLES, Entry, parse_statement
from app.services.statement_text import (
    BANK_FEE,
    CARD_BILL,
    CARD_PAYMENT,
    CASH_OUT,
    KEYWORDS,
    PROFIT,
    REFUND,
    SALARY,
    readable_name,
    safe_note,
)

# Words that find one of the person's own categories, on top of the merchant directory's.
SYNONYMS = {
    **CATEGORY_SYNONYMS,
    "Bank charges": ("bank charge", "bank fee", "charges", "fees"),
    "Cash": ("cash", "atm"),
    "Salary": ("salary", "wage", "pay", "job"),
    "Profit": ("profit", "interest", "invest", "dividend"),
    "Refunds": ("refund", "cashback"),
}
# These are also ordinary words or places on a statement, so the name alone proves nothing.
AMBIGUOUS_NAMES = {"metro", "ke", "gourmet", "broadway", "subway", "united", "delta", "emirates", "target", "nol", "rta"}


def _own_account(db: Session, user_id: UUID, account_id: UUID, *, lock: bool = False) -> Account:
    stmt = select(Account).where(Account.id == account_id, Account.user_id == user_id)
    account = db.scalar(stmt.with_for_update() if lock else stmt)
    if account is None:
        raise AuthError("Account not found", status_code=404)
    return account


# --- Reading ----------------------------------------------------------------


def read_statement(
    db: Session,
    user: User,
    *,
    account_id: UUID,
    data: bytes,
    file_name: str,
    password: str | None,
    columns: dict[str, int] | None,
    day_first: bool | None,
) -> StatementPreview:
    account = _own_account(db, user.id, account_id)
    if columns is not None:
        columns = {role: at for role, at in columns.items() if role in ROLES and isinstance(at, int) and at >= 0}
    account_type, country = account.account_type, user.country_code
    db.rollback()  # reading a long PDF takes a while; don't hold a database connection for it
    sheet = open_statement(data, file_name, password)

    def parse(chosen: dict[str, int] | None):
        return parse_statement(
            sheet,
            credit_card=account_type == "credit",
            country=country,
            columns=chosen,
            day_first=day_first,
        )

    statement = parse(columns)
    if not statement.entries and columns is None:
        saved = db.scalar(
            select(StatementLayout.columns).where(
                StatementLayout.user_id == user.id, StatementLayout.layout == statement.layout
            )
        )
        if saved:
            statement = parse(saved)
    elif statement.entries and columns:
        db.execute(
            insert(StatementLayout)
            .values(user_id=user.id, layout=statement.layout, columns=columns)
            .on_conflict_do_update(constraint="uq_statement_layouts_user_layout", set_={"columns": columns})
        )
        db.commit()

    if not statement.entries and not statement.columns:
        raise AuthError("We couldn't find any transactions in this file.", status_code=422)
    entries = statement.entries
    return StatementPreview(
        rows=_suggest(db, user, account, entries) if entries else [],
        date_from=entries[0].occurred_on if entries else None,
        date_to=entries[-1].occurred_on if entries else None,
        closing_balance=statement.closing_balance,
        balance_checked=statement.balance_checked,
        balance_errors=statement.balance_errors,
        totals_match=statement.totals_match,
        day_first=statement.day_first,
        dates_unclear=statement.dates_unclear,
        columns=[
            StatementColumn(index=i, title=title, samples=samples)
            for i, (title, samples) in enumerate(statement.columns)
        ],
    )


def known_merchant(description: str, country: str | None):
    """A well-known name anywhere in the bank's wording, longest first: "...KFC GULBERG..." -> KFC."""
    words = (merchant_key(description) or "").split()
    for size in range(min(4, len(words)), 0, -1):
        for at in range(len(words) - size + 1):
            name = " ".join(words[at : at + size])
            entry = _DIRECTORY_INDEX.get(name)
            if entry and len(name) >= 3 and name not in AMBIGUOUS_NAMES and entry.available_in(country):
                return entry
    return None


class _Suggester:
    """Loads what is needed once, so a long statement doesn't mean a query per line."""

    def __init__(self, db: Session, user: User) -> None:
        self.country = user.country_code
        self.categories = list(db.scalars(select(Category).where(Category.user_id == user.id)).all())
        self.by_id = {c.id: c for c in self.categories}
        self.chosen: dict[str, UUID] = {}
        past: dict[str, Counter[UUID]] = defaultdict(Counter)
        for name, category_id, n in db.execute(
            select(Transaction.merchant, Transaction.category_id, func.count())
            .where(
                Transaction.user_id == user.id,
                Transaction.merchant.is_not(None),
                Transaction.category_id.is_not(None),
            )
            .group_by(Transaction.merchant, Transaction.category_id)
        ).all():
            if key := merchant_key(name):
                past[key][category_id] += n
        for key, counts in past.items():
            self.chosen[key] = counts.most_common(1)[0][0]
        for key, category_id in db.execute(
            select(MerchantMemory.merchant_key, MerchantMemory.category_id).where(
                MerchantMemory.user_id == user.id, MerchantMemory.category_id.is_not(None)
            )
        ).all():
            self.chosen[key] = category_id

    def fill(self, row: StatementRow, text: str, *, card: bool = False) -> None:
        kind = "income" if row.direction == "in" else "expense"
        entry = known_merchant(text, self.country)
        topic = None
        if CASH_OUT.search(text) and row.direction == "out":
            row.merchant, topic = "Cash withdrawal", "Cash"
        elif entry:
            row.merchant, topic = entry.name, entry.category
        else:
            row.merchant = readable_name(text)
            topic = next((name for name, pattern in KEYWORDS if pattern.search(text)), None)
            if BANK_FEE.search(text):
                # The bank's own words say which fee or tax it is.
                row.merchant, topic = safe_note(text)[:80], "Bank charges"
        if kind == "income":
            topic = (
                "Salary" if SALARY.search(text)
                else "Refunds" if card or REFUND.search(text)  # a card is only credited by refunds and payments
                else "Profit" if PROFIT.search(text)
                else None
            )

        remembered = self.by_id.get(self.chosen.get(merchant_key(row.merchant) or ""))  # type: ignore[arg-type]
        if remembered and remembered.kind == kind:
            row.category_id = remembered.id
        elif topic:
            for word in SYNONYMS.get(topic, (topic.lower(),)):
                for category in self.categories:
                    if category.kind == kind and word in category.name.lower():
                        row.category_id = category.id
                        return
            row.new_category = topic


def _suggest(db: Session, user: User, account: Account, entries: list[Entry]) -> list[StatementRow]:
    suggest = _Suggester(db, user)
    others = [a for a in db.scalars(select(Account).where(Account.user_id == user.id)).all() if a.id != account.id]
    cards = [a for a in others if a.account_type == "credit"]
    banks = [a for a in others if a.account_type == "bank"]
    rows = []
    for e in entries:
        row = StatementRow(
            occurred_on=e.occurred_on,
            description=safe_note(e.description),
            amount=e.amount,
            direction="in" if e.direction == "in" else "out",
            unsure=e.unsure,
        )
        if account.account_type == "credit":
            card_bill = row.direction == "in" and CARD_PAYMENT.search(e.description) and not REFUND.search(e.description)
            choices = banks
        else:
            card_bill = row.direction == "out" and CARD_BILL.search(e.description)
            choices = cards
        if card_bill:
            # Paying a card moves money between the person's own accounts; it isn't spending.
            row.is_transfer = True
            row.merchant = "Card payment"
            row.other_account_id = choices[0].id if len(choices) == 1 else None
        else:
            suggest.fill(row, e.description, card=account.account_type == "credit")
        rows.append(row)
    _mark_duplicates(db, user.id, account.id, rows)
    return rows


def _mark_duplicates(db: Session, user_id: UUID, account_id: UUID, rows: list[StatementRow]) -> None:
    """Each saved transaction explains at most one line, so two equal purchases on one day both count."""
    days = [r.occurred_on for r in rows]
    saved: dict[tuple[str, Decimal], list[tuple[date, bool]]] = defaultdict(list)
    for t in db.scalars(
        select(Transaction).where(
            Transaction.user_id == user_id,
            or_(Transaction.account_id == account_id, Transaction.transfer_account_id == account_id),
            Transaction.occurred_on.between(min(days) - timedelta(days=3), max(days) + timedelta(days=3)),
        )
    ).all():
        came_in = t.txn_type == "income" or (t.txn_type == "transfer" and t.transfer_account_id == account_id)
        saved[("in" if came_in else "out", Decimal(t.amount))].append((t.occurred_on, t.txn_type == "transfer"))
    # Exact dates first, so a nearby purchase of the same price doesn't take their match.
    for days_apart in (0, 1, 3):
        for row in rows:
            if row.duplicate:
                continue
            matches = saved.get((row.direction, row.amount), [])
            for match in matches:
                gap = abs((match[0] - row.occurred_on).days)
                # Banks post card bills a few days late.
                if gap <= days_apart and (days_apart < 3 or match[1]):
                    row.duplicate = True
                    matches.remove(match)
                    break


# --- Saving -----------------------------------------------------------------


def _categories_for(db: Session, user_id: UUID, payload: StatementImportCreate) -> dict[tuple[str, str], UUID]:
    """(kind, lower-case name) -> id, creating the suggested ones the person kept."""
    existing = {c.name.lower(): c for c in db.scalars(select(Category).where(Category.user_id == user_id)).all()}
    found: dict[tuple[str, str], UUID] = {}
    for row in payload.rows:
        name = " ".join((row.new_category or "").split())
        kind = "income" if row.direction == "in" else "expense"
        if not name or row.category_id or row.is_transfer or (kind, name.lower()) in found:
            continue
        category = existing.get(name.lower())
        if category is None:
            category = Category(user_id=user_id, name=name, kind=kind)
            db.add(category)
            db.flush()
            existing[name.lower()] = category
        if category.kind == kind:
            found[(kind, name.lower())] = category.id
    return found


def _net_after(db: Session, account_id: UUID, day: date) -> Decimal:
    """What entries already in the app, dated after the statement, did to this account."""
    total = Decimal("0")
    for t in db.scalars(
        select(Transaction).where(
            or_(Transaction.account_id == account_id, Transaction.transfer_account_id == account_id),
            Transaction.occurred_on > day,
        )
    ).all():
        came_in = t.txn_type == "income" or (t.txn_type == "transfer" and t.transfer_account_id == account_id)
        total += Decimal(t.amount) if came_in else -Decimal(t.amount)
    return total


def save_import(db: Session, user: User, payload: StatementImportCreate) -> StatementImport:
    account = _own_account(db, user.id, payload.account_id, lock=True)
    # A resend after a lost reply must not save everything twice.
    earlier = db.scalar(
        select(StatementImport).where(
            StatementImport.user_id == user.id, StatementImport.client_key == payload.client_key
        )
    )
    if earlier:
        return earlier

    wanted_accounts = {r.other_account_id for r in payload.rows if r.is_transfer}
    others = {
        a.id: a
        for a in db.scalars(
            select(Account)
            .where(Account.user_id == user.id, Account.id.in_(wanted_accounts - {None}))
            .order_by(Account.id)
            .with_for_update()
        ).all()
    }
    if any(a not in others or a == account.id for a in wanted_accounts):
        raise AuthError("Choose the other account for each transfer.", status_code=422)
    if any(a.currency_code != account.currency_code for a in others.values()):
        raise AuthError("Currency mismatch between accounts", status_code=400)
    kinds = dict(
        db.execute(
            select(Category.id, Category.kind).where(
                Category.user_id == user.id, Category.id.in_({r.category_id for r in payload.rows} - {None})
            )
        ).all()
    )
    created = _categories_for(db, user.id, payload)

    days = [r.occurred_on for r in payload.rows]
    money_in = sum((r.amount for r in payload.rows if r.direction == "in"), Decimal("0"))
    money_out = sum((r.amount for r in payload.rows if r.direction == "out"), Decimal("0"))
    effect = money_in - money_out
    before = Decimal(account.balance)
    after = before
    if payload.balance == "add":
        after = before + effect
    elif payload.balance == "statement" and payload.closing_balance is not None:
        after = payload.closing_balance + _net_after(db, account.id, max(days))

    batch = StatementImport(
        user_id=user.id,
        account_id=account.id,
        client_key=payload.client_key,
        file_name=payload.file_name.strip()[:160],
        date_from=min(days),
        date_to=max(days),
        saved=len(payload.rows),
        money_in=money_in,
        money_out=money_out,
        balance_adjustment=after - before - effect,
        moved_other_accounts=payload.balance == "add",
    )
    db.add(batch)
    db.flush()
    account.balance = after

    alerts: set[tuple[UUID, date]] = set()
    today = date.today()
    for r in payload.rows:
        came_in = r.direction == "in"
        kind = "income" if came_in else "expense"
        category_id = r.category_id if kinds.get(r.category_id) == kind else None
        if category_id is None and r.new_category:
            category_id = created.get((kind, " ".join(r.new_category.split()).lower()))
        txn = Transaction(
            user_id=user.id,
            account_id=account.id,
            txn_type=kind,
            category_id=category_id,
            amount=r.amount,
            currency_code=account.currency_code,
            occurred_on=r.occurred_on,
            merchant=(r.merchant or "").strip() or None,
            note=safe_note(r.description) or None,
            import_id=batch.id,
        )
        if r.is_transfer:
            other = others[r.other_account_id]  # type: ignore[index]
            txn.txn_type, txn.category_id = "transfer", None
            txn.account_id = other.id if came_in else account.id
            txn.transfer_account_id = account.id if came_in else other.id
            # Otherwise the person's balances already include the payment.
            if batch.moved_other_accounts:
                other.balance = Decimal(other.balance) + (-r.amount if came_in else r.amount)
        elif kind == "expense" and category_id and (r.occurred_on.year, r.occurred_on.month) == (today.year, today.month):
            # Going over budget in an old month is not news.
            alerts.add((category_id, today.replace(day=1)))
        db.add(txn)
    db.flush()
    for category_id, month in alerts:
        check_budget_alert(db, user.id, category_id, month)
    db.commit()
    db.refresh(batch)
    return batch


def list_imports(db: Session, user_id: UUID) -> list[StatementImport]:
    return list(
        db.scalars(
            select(StatementImport)
            .where(StatementImport.user_id == user_id)
            .order_by(StatementImport.created_at.desc())
            .limit(20)
        ).all()
    )


def undo_import(db: Session, user_id: UUID, import_id: UUID) -> StatementImportUndone:
    batch = db.scalar(
        select(StatementImport)
        .where(StatementImport.id == import_id, StatementImport.user_id == user_id)
        .with_for_update()
    )
    if batch is None:
        raise AuthError("This import was already undone.", status_code=404)
    rows = list(
        db.scalars(select(Transaction).where(Transaction.import_id == batch.id, Transaction.user_id == user_id)).all()
    )
    ids = [t.id for t in rows]
    shared = set(db.scalars(select(TransactionSplit.transaction_id).where(TransactionSplit.transaction_id.in_(ids))))
    shared |= set(db.scalars(select(Iou.transaction_id).where(Iou.transaction_id.in_(ids))))
    accounts = {
        a.id: a
        for a in db.scalars(select(Account).where(Account.user_id == user_id).order_by(Account.id).with_for_update())
    }
    removed = 0
    for t in rows:
        if t.id in shared or t.group_id is not None:
            continue
        amount = Decimal(t.amount)
        sides = [(t.account_id, -amount if t.txn_type == "income" else amount), (t.transfer_account_id, -amount)]
        for account_id, change in sides:
            if account_id in accounts and (account_id == batch.account_id or batch.moved_other_accounts):
                accounts[account_id].balance = Decimal(accounts[account_id].balance) + change
        db.execute(TransactionEdit.__table__.delete().where(TransactionEdit.transaction_id == t.id))
        db.delete(t)
        removed += 1
    account = accounts[batch.account_id]
    account.balance = Decimal(account.balance) - Decimal(batch.balance_adjustment)
    db.flush()
    db.execute(update(Transaction).where(Transaction.import_id == batch.id).values(import_id=None))
    db.delete(batch)
    db.commit()
    return StatementImportUndone(removed=removed, kept=len(rows) - removed)
