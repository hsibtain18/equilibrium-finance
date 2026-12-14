"""Answer read-only questions about the user's own ledger.

The LLM (optional) only maps a question to a fixed intent; every number comes from SQL.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.countries import display_money, set_display_currency
from app.models.account import Account
from app.models.category import Category
from app.models.iou import Iou
from app.models.person import Person
from app.models.transaction import Transaction
from app.schemas.ai import AskResponse, AskRow
from app.services.ai_parse import (
    AiParseError,
    AiScopeError,
    Catalog,
    call_ollama,
    extract_json_object,
    load_catalog,
)
from app.services.profile import user_currency
from app.services.ai_text import CATEGORY_KEYWORDS, STOPWORDS, category_key_for, find_mentions, resolve_category

INTENTS = (
    "spend_total",
    "income_total",
    "top_categories",
    "top_merchants",
    "balance",
    "owed_to_me",
    "i_owe",
    "budget_status",
)

ASK_OUT_OF_SCOPE = (
    "I can only answer questions about your own money, e.g. \"How much did I spend on food this month?\", "
    "\"Who owes me?\", or \"What's my HBL balance?\""
)

_FINANCE_Q_RE = re.compile(
    r"\b(spend|spent|spending|kharch\w*|expense\w*|cost|paid|pay|balance|paise|paisay|money|cash|budget|"
    r"owe|owes|lene|dene|udhaa?r|income|earn\w*|salary|kamaya|kamaye|top|most|merchant\w*|categor\w*|"
    r"transaction\w*|bacha|left|saving\w*|kitna|kitne|how\s+much)\b",
    re.I,
)

_MONTH_NAMES = {name.lower(): idx for idx, name in enumerate(calendar.month_name) if name}
_MONTH_NAMES.update({name.lower(): idx for idx, name in enumerate(calendar.month_abbr) if name})
# Short forms ("may", "mar") only count after "in" so ordinary words are not read as months.
_MONTH_RE = re.compile(
    r"\b(in\s+)?(" + "|".join(sorted(_MONTH_NAMES, key=len, reverse=True)) + r")\b", re.I
)
_ALL_CATEGORY_WORDS = frozenset(CATEGORY_KEYWORDS) | frozenset(
    w for words in CATEGORY_KEYWORDS.values() for w in words
)

_PERIOD_WORDS = frozenset(
    "today yesterday week month year days day last this pichle pichla is mahine mahina hafte hafta saal aaj kal".split()
)


@dataclass
class Period:
    label: str
    start: date
    end: date  # exclusive


def _month_bounds(year: int, month: int) -> tuple[date, date]:
    start = date(year, month, 1)
    end = date(year + (month == 12), (month % 12) + 1, 1)
    return start, end


def resolve_period(question: str, today: date, key: str | None = None) -> Period:
    q = question.lower()
    tomorrow = today + timedelta(days=1)

    def is_(*patterns: str) -> bool:
        return key in patterns or any(re.search(p, q) for p in patterns if p.startswith("\\"))

    if is_("today", r"\btoday\b", r"\baa?j\b"):
        return Period("today", today, tomorrow)
    if is_("yesterday", r"\byesterday\b", r"\bkal\b"):
        return Period("yesterday", today - timedelta(days=1), today)
    days = re.search(r"\b(?:last|past|pichle)\s+(\d{1,3})\s+(?:days?|din)\b", q)
    if days or key == "last_30_days":
        n = int(days.group(1)) if days else 30
        return Period(f"last {n} days", today - timedelta(days=n - 1), tomorrow)
    monday = today - timedelta(days=today.weekday())
    if is_("last_week", r"\blast\s+week\b", r"\bpichl[ae]y?\s+haft[ae]\b"):
        return Period("last week", monday - timedelta(days=7), monday)
    if is_("this_week", r"\bthis\s+week\b", r"\bis\s+haft[ae]\b"):
        return Period("this week", monday, tomorrow)
    if is_("last_month", r"\blast\s+month\b", r"\bpichl[ae]y?\s+mahin[ae]\b"):
        prev = today.replace(day=1) - timedelta(days=1)
        start, end = _month_bounds(prev.year, prev.month)
        return Period("last month", start, end)
    if is_("this_year", r"\bthis\s+year\b", r"\bis\s+saal\b"):
        return Period("this year", date(today.year, 1, 1), tomorrow)
    if is_("last_year", r"\blast\s+year\b", r"\bpichl[ae]y?\s+saal\b"):
        return Period("last year", date(today.year - 1, 1, 1), date(today.year, 1, 1))
    month = _MONTH_RE.search(q) if key is None else None
    if month and (month.group(1) or len(month.group(2)) > 3):
        idx = _MONTH_NAMES[month.group(2).lower()]
        year = today.year if idx <= today.month else today.year - 1
        start, end = _month_bounds(year, idx)
        return Period(f"{calendar.month_name[idx]} {year}", start, min(end, tomorrow))
    start, _ = _month_bounds(today.year, today.month)
    return Period("this month", start, tomorrow)


def _rule_intent(question: str) -> str | None:
    q = question.lower()
    if re.search(r"\bowes?\s+me\b|\bwho\s+owes\b|\blene\b", q):
        return "owed_to_me"
    if re.search(r"\b(?:do\s+)?i\s+owe\b|\bdene\b", q):
        return "i_owe"
    if re.search(r"\bbudget|\blimit\b", q):
        return "budget_status"
    if re.search(r"\bbalance\b|\bkitne\s+paise\b|\bhow\s+much\s+(?:money|cash)\b|\bbacha\b|\bhave\s+left\b", q):
        return "balance"
    if re.search(r"\b(top|most|biggest|highest|zyada)\b", q):
        if re.search(r"\b(merchant\w*|shop\w*|where|kahan|store\w*)\b", q):
            return "top_merchants"
        return "top_categories"
    if re.search(r"\b(income|earn\w*|salary|kamaya|kamaye|received)\b", q):
        return "income_total"
    if re.search(r"\b(spend|spent|spending|kharch\w*|expense\w*|cost|paid|pay)\b", q):
        return "spend_total"
    return None


def _llm_intent(question: str, catalog: Catalog, today: date) -> dict[str, str | None]:
    categories = ", ".join(name for _, name, _ in catalog.categories) or "(none)"
    accounts = ", ".join(name for _, name in catalog.accounts) or "(none)"
    system = (
        "You classify questions about the user's own personal finance ledger. "
        "Reply with ONLY JSON: {\"intent\":one of "
        + "|".join(INTENTS)
        + "|out_of_scope,\"period\":today|yesterday|this_week|last_week|this_month|last_month|this_year|"
        "last_year|last_30_days,\"category\":string|null,\"merchant\":string|null,\"account\":string|null}. "
        "Questions may be English or Roman Urdu. Anything not about the user's own money is out_of_scope. "
        f"Today is {today.isoformat()}. Categories: {categories}. Accounts: {accounts}."
    )
    data = extract_json_object(call_ollama(question, system))
    return {k: (str(v) if v is not None else None) for k, v in data.items()}


def _fmt(amount: Decimal) -> str:
    return display_money(amount)


def _merchant_hint(question: str) -> str | None:
    """'at X' / 'from X' always names a merchant; 'on X' only when X is not a category word."""
    match = re.search(r"\b(on|at|pe|par|from)\s+([a-z][a-z0-9\-]{1,40})\b", question, re.I)
    if not match:
        return None
    word = match.group(2).lower()
    if word in STOPWORDS or word in _PERIOD_WORDS:
        return None
    if match.group(1).lower() in {"on", "pe", "par"} and word in _ALL_CATEGORY_WORDS:
        return None
    return word


def _expense_query(user_id: UUID, period: Period, txn_type: str):
    return (
        Transaction.user_id == user_id,
        Transaction.txn_type == txn_type,
        Transaction.occurred_on >= period.start,
        Transaction.occurred_on < period.end,
    )


def answer_question(db: Session, user_id: UUID, question: str, today: date | None = None) -> AskResponse:
    base = today or date.today()
    set_display_currency(user_currency(db, user_id))
    if not _FINANCE_Q_RE.search(question):
        raise AiScopeError(ASK_OUT_OF_SCOPE, status_code=422)

    catalog = load_catalog(db, user_id)
    intent = _rule_intent(question)
    source = "rules"
    period_key: str | None = None
    category_hint: str | None = None
    merchant_hint: str | None = None
    account_hint: str | None = None

    # A paid model is never called from here: questions with a fixed meaning are answered by rules for free.
    if intent is None and settings.llm_enabled and not settings.ai_quota_enforced:
        try:
            data = _llm_intent(question, catalog, base)
        except AiParseError:
            data = {}
        if data.get("intent") in INTENTS:
            intent = data["intent"]
            period_key = data.get("period")
            category_hint = data.get("category")
            merchant_hint = data.get("merchant")
            account_hint = data.get("account")
            source = "llm"
    if intent is None:
        raise AiScopeError(ASK_OUT_OF_SCOPE, status_code=422)

    period = resolve_period(question, base, period_key)

    if intent in {"spend_total", "income_total"}:
        txn_type = "expense" if intent == "spend_total" else "income"
        mentioned = find_mentions(question, [(uid, name) for uid, name, _ in catalog.categories])
        category: tuple[UUID, str] | None = None
        merchant: str | None = None
        if mentioned:
            category = (mentioned[0].id, mentioned[0].name)
        elif category_hint:
            category = resolve_category(category_hint, catalog.categories, txn_type)
        else:
            merchant = merchant_hint or _merchant_hint(question)
            if merchant is None:
                category = resolve_category(category_key_for(question), catalog.categories, txn_type)
        filters = list(_expense_query(user_id, period, txn_type))
        if category:
            filters.append(Transaction.category_id == category[0])
        if merchant:
            filters.append(Transaction.merchant.ilike(f"%{merchant}%"))
        total, count = db.execute(
            select(func.coalesce(func.sum(Transaction.amount), 0), func.count(Transaction.id)).where(*filters)
        ).one()
        total = Decimal(total or 0)
        scope = f" on {category[1]}" if category else (f" at {merchant.title()}" if merchant else "")
        verb = "spent" if txn_type == "expense" else "received"
        answer = f"You {verb} {_fmt(total)}{scope} {period.label} ({count} transaction{'s' if count != 1 else ''})."
        return AskResponse(
            intent=intent, answer=answer, period_label=period.label, date_from=period.start,
            date_to=period.end - timedelta(days=1), total=total, source=source,
        )

    if intent in {"top_categories", "top_merchants"}:
        label_col = Category.name if intent == "top_categories" else Transaction.merchant
        stmt = select(label_col, func.sum(Transaction.amount).label("total")).where(
            *_expense_query(user_id, period, "expense")
        )
        if intent == "top_categories":
            stmt = stmt.outerjoin(Category, Category.id == Transaction.category_id)
        rows = db.execute(stmt.group_by(label_col).order_by(func.sum(Transaction.amount).desc()).limit(5)).all()
        items = [AskRow(label=label or "Uncategorized", amount=Decimal(total)) for label, total in rows]
        what = "categories" if intent == "top_categories" else "merchants"
        answer = (
            f"Top {what} {period.label}: " + ", ".join(f"{r.label} {_fmt(r.amount)}" for r in items) + "."
            if items else f"No spending recorded {period.label}."
        )
        return AskResponse(
            intent=intent, answer=answer, period_label=period.label, date_from=period.start,
            date_to=period.end - timedelta(days=1), rows=items, source=source,
        )

    if intent == "balance":
        accounts = db.scalars(select(Account).where(Account.user_id == user_id).order_by(Account.name)).all()
        mentioned = find_mentions(f"{question} {account_hint or ''}", [(a.id, a.name) for a in accounts])
        chosen = [a for a in accounts if a.id in {m.id for m in mentioned}] or list(accounts)
        items = [AskRow(label=a.name, amount=Decimal(a.balance), detail=a.account_type) for a in chosen]
        spendable = sum(
            (Decimal(a.balance) for a in chosen if a.account_type in {"cash", "bank", "wallet"}), Decimal("0")
        )
        if len(chosen) == 1:
            answer = f"{chosen[0].name} balance is {_fmt(Decimal(chosen[0].balance))}."
        else:
            answer = f"Spendable across cash, bank and wallets: {_fmt(spendable)}."
        return AskResponse(intent=intent, answer=answer, total=spendable if len(chosen) != 1 else items[0].amount, rows=items, source=source)

    if intent in {"owed_to_me", "i_owe"}:
        direction = "they_owe" if intent == "owed_to_me" else "i_owe"
        rows = db.execute(
            select(Person.display_name, func.sum(Iou.remaining_amount))
            .join(Person, Person.id == Iou.person_id)
            .where(Iou.owner_user_id == user_id, Iou.direction == direction, Iou.status == "open")
            .group_by(Person.display_name)
            .order_by(func.sum(Iou.remaining_amount).desc())
        ).all()
        items = [AskRow(label=name, amount=Decimal(total)) for name, total in rows]
        total = sum((r.amount for r in items), Decimal("0"))
        if not items:
            answer = "Nobody owes you anything right now." if direction == "they_owe" else "You don't owe anyone right now."
        elif direction == "they_owe":
            answer = f"People owe you {_fmt(total)}: " + ", ".join(f"{r.label} {_fmt(r.amount)}" for r in items) + "."
        else:
            answer = f"You owe {_fmt(total)}: " + ", ".join(f"{r.label} {_fmt(r.amount)}" for r in items) + "."
        return AskResponse(intent=intent, answer=answer, total=total, rows=items, source=source)

    from app.services.v1_features import list_budgets

    budgets = list_budgets(db, user_id, base.year, base.month)
    items = [
        AskRow(
            label=b.category_name or "Budget",
            amount=Decimal(b.spent_amount),
            detail=f"of {_fmt(Decimal(b.limit_amount))} ({b.progress_pct:.0f}%)",
        )
        for b in budgets
    ]
    if not items:
        answer = "No budgets set for this month."
    else:
        over = [b for b in budgets if b.progress_pct >= 100]
        near = [b for b in budgets if 80 <= b.progress_pct < 100]
        parts = [f"{len(items)} budget{'s' if len(items) != 1 else ''} this month"]
        if over:
            parts.append("over: " + ", ".join(b.category_name or "?" for b in over))
        if near:
            parts.append("close to limit: " + ", ".join(b.category_name or "?" for b in near))
        if not over and not near:
            parts.append("all on track")
        answer = "; ".join(parts) + "."
    return AskResponse(intent="budget_status", answer=answer, period_label="this month", rows=items, source=source)
