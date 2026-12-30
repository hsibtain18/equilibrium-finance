"""One AI query -> one JSON plan -> preview -> apply.

* The model only reads the text and returns an ordered list of actions (see schemas/ai_plan.py).
  Money maths, name matching and every database write happen in this file, never in the model.
* One query is one job: either a chain of write steps (create account -> add expense -> split it)
  or a single question. A question that rides along with write steps is not run; it is handed
  back in `deferred` so the user can send it as their own query.
* The typed text is never stored. Only the validated actions travel back to the client, and the
  client sends those (not the text) to apply.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.countries import display_currency, money_prefix, set_display_currency
from app.models.group import ExpenseGroup, ExpenseGroupMember
from app.models.split import TransactionSplit
from app.models.transaction import Transaction
from app.models.user import User
from app.schemas.ai_plan import (
    WRITE_TYPES,
    AddIou,
    AddRecurring,
    AddTransaction,
    AddTransfer,
    CreateAccount,
    CreateTrip,
    ParsedPlan,
    PlanAction,
    PlanApplyResponse,
    PlanResponse,
    PlanStep,
    QueryTransactions,
    QuotaPublic,
    SplitLinePreview,
    is_self,
)
from app.schemas.ledger import AccountCreate, TransactionCreate
from app.schemas.recurring import RecurringCreate
from app.schemas.v1_extra import (
    ExpenseCreateV2,
    GroupCreate,
    IouCreate,
    PersonCreate,
    SplitLine,
    TransferCreate,
)
from app.services import ai_quota, plan
from app.services.ai_llm import LlmError, chat_json
from app.services.ai_parse import (
    AiParseError,
    AiScopeError,
    Catalog,
    _match_name,
    assert_finance_scope,
    extract_json_object,
    load_catalog,
)
from app.services.ai_text import resolve_category
from app.services.auth import AuthError
from app.services.ledger import create_account, create_transaction
from app.services.merchants import remember_category
from app.services.recurring import create_recurring
from app.services.expenses import create_expense_v2, create_transfer
from app.services.groups import create_group
from app.services.people import create_iou, create_person
from app.services.split_lines import resolve_splits

_ACTION = TypeAdapter(PlanAction)

# ---------------------------------------------------------------------------
# Prompt
# ---------------------------------------------------------------------------

# Everything above the "Context" line is identical for every user so providers can cache it.
_PROMPT_RULES = """You turn one short message about personal money into ONE JSON plan for a finance app.
Reply with JSON only, shaped exactly like this:
{"relevant": true|false, "reason": string|null, "actions": [ ... ], "deferred": [string]}

Scope: ONLY money records and questions about the user's own transactions (spending, income, accounts,
transfers, IOUs, splitting bills, trips, recurring bills). Anything else (science, general knowledge, chat,
coding, news, "what is a quantum computer") is out of scope: reply {"relevant": false, "reason": "...", "actions": [], "deferred": []}.

Allowed actions (use "ref" on create_* steps so later steps can point at them):
1. {"type":"create_account","ref":string|null,"name":string,"account_type":"bank|cash|wallet|credit","opening_balance":number|null}
2. {"type":"create_trip","ref":string|null,"name":string,"members":[string]}
3. {"type":"add_transaction","kind":"expense|income","account":string|null,"account_ref":string|null,"trip":string|null,"trip_ref":string|null,"amount":number,"category":string|null,"merchant":string|null,"note":string|null,"occurred_on":"YYYY-MM-DD"|null,"paid_by":"me"|string,"split":null|{"mode":"equal|percent|exact|shares","parts":[{"person":"me"|string,"percent":number|null,"amount":number|null,"shares":number|null}]}}
4. {"type":"add_transfer","from_account":string|null,"from_account_ref":string|null,"to_account":string|null,"to_account_ref":string|null,"amount":number,"occurred_on":"YYYY-MM-DD"|null,"note":string|null}
5. {"type":"add_iou","person":string,"direction":"they_owe|i_owe","amount":number,"note":string|null}
6. {"type":"add_recurring","kind":"expense|income","account":string|null,"account_ref":string|null,"amount":number,"category":string|null,"merchant":string|null,"note":string|null,"frequency":"daily|weekly|monthly|yearly","interval":1,"day_of_month":number|null,"start_on":"YYYY-MM-DD"|null}
7. {"type":"query_transactions","filter":{"category":string|null,"merchant":string|null,"with_person":string|null,"date_range":{"from":"YYYY-MM-DD"|null,"to":"YYYY-MM-DD"|null}|null},"aggregate":"sum|count|list"}

Rules:
- Order matters: put create_account / create_trip first, then steps that use them via account_ref / trip_ref.
- split.parts must list EVERYONE who shares the bill, including "me" when the user is part of it.
- NEVER work out split amounts. Give mode and parts; only fill percent/amount/shares when the user stated them.
- paid_by is "me" unless the user says someone else paid.
- One message = one job. If it mixes saving things with a question (for example "...and how much did I spend at Khaadi?"),
  return ONLY the saving steps and put the question, in the user's own words, into "deferred". Never put a query_transactions
  action next to write actions. If there are several questions, keep the first and defer the rest.
- At most 8 actions. If the user asks for more, keep the first 8 and defer the rest as text.
- Roman Urdu is fine: aaj=today, kal=yesterday, hazar=1000, lakh=100000, k=1000, udhaar=loan, kharcha=expense.
- Use names from the known lists when they match; otherwise use the name the user wrote.
"""


def build_system_prompt(catalog: Catalog, today: date) -> str:
    accounts = ", ".join(name for _, name in catalog.accounts) or "(none)"
    categories = ", ".join(name for _, name, _ in catalog.categories) or "(none)"
    people = ", ".join(name for _, name in catalog.people) or "(none)"
    return (
        _PROMPT_RULES
        + f"\nContext: today is {today.isoformat()} ({today.strftime('%A')}). The profile has ONE currency, {catalog.currency}; never convert or mention another currency.\n"
        + f"Known accounts: {accounts}.\nKnown categories: {categories}.\nKnown friends: {people}.\n"
    )


# ---------------------------------------------------------------------------
# Reading the model's JSON
# ---------------------------------------------------------------------------

_DEFERRED_GENERIC = "Another question in your message was not run. Ask it as its own query."


def _clean_deferred(raw: object) -> list[str]:
    if not isinstance(raw, list):
        return []
    out = [" ".join(str(x).split())[:240] for x in raw if str(x).strip()]
    return list(dict.fromkeys(out))[:3]


def separate_actions(actions: list[PlanAction], deferred: list[str], max_actions: int) -> tuple[list[PlanAction], list[str]]:
    """Enforce one job per query: writes xor one question, capped in length."""
    writes = [a for a in actions if a.type in WRITE_TYPES]
    queries = [a for a in actions if a.type == "query_transactions"]
    notes = list(deferred)
    if writes:
        kept: list[PlanAction] = writes
        if queries and not notes:
            notes.append(_DEFERRED_GENERIC)
    else:
        kept = queries[:1]
        if len(queries) > 1 and not notes:
            notes.append(_DEFERRED_GENERIC)
    if len(kept) > max_actions:
        notes.append(f"{len(kept) - max_actions} more step(s) were left out (limit {max_actions} per query).")
        kept = kept[:max_actions]
    return kept, notes[:4]


def parse_plan(content: str, max_actions: int | None = None) -> ParsedPlan:
    limit = max_actions or settings.ai_plan_max_actions
    data = extract_json_object(content)
    relevant = data.get("relevant", True)
    if isinstance(relevant, str):
        relevant = relevant.strip().lower() not in {"false", "0", "no"}
    if relevant is False:
        reason = str(data.get("reason") or "").strip()
        raise AiScopeError(
            reason or "Only questions and entries about your own money can be handled here.", status_code=422
        )
    raw = data.get("actions")
    if not isinstance(raw, list):
        raise AiParseError("Model reply had no action list.", status_code=502)
    good: list[PlanAction] = []
    rejected: list[str] = []
    for idx, entry in enumerate(raw, start=1):
        try:
            good.append(_ACTION.validate_python(entry))
        except ValidationError as exc:
            first = exc.errors()[0] if exc.errors() else {"msg": "invalid"}
            kind = entry.get("type") if isinstance(entry, dict) else "?"
            rejected.append(f"step {idx} ({kind}): {first.get('msg')}")
    kept, deferred = separate_actions(good, _clean_deferred(data.get("deferred")), limit)
    return ParsedPlan(actions=kept, deferred=deferred, rejected=rejected)


# ---------------------------------------------------------------------------
# Money helpers
# ---------------------------------------------------------------------------


def rs(value: Decimal | int | float | str) -> str:
    amount = Decimal(str(value)).quantize(Decimal("0.01"))
    text = f"{amount:,.2f}"
    if text.endswith(".00"):
        text = text[:-3]
    return f"{money_prefix(display_currency())}{text}"


def _next_day_of_month(today: date, day: int) -> date:
    def clamp(y: int, m: int) -> date:
        return date(y, m, min(day, calendar.monthrange(y, m)[1]))

    this = clamp(today.year, today.month)
    if this >= today:
        return this
    y, m = (today.year + 1, 1) if today.month == 12 else (today.year, today.month + 1)
    return clamp(y, m)


# ---------------------------------------------------------------------------
# The walker: preview (nothing written) and apply (really writes) share one code path
# ---------------------------------------------------------------------------


@dataclass
class _Ent:
    id: UUID
    name: str
    virtual: bool = False  # will be created by this plan (preview) - id is a placeholder


@dataclass
class _Runner:
    db: Session
    user: User
    execute: bool
    catalog: Catalog = field(init=False)
    accounts: dict[str, _Ent] = field(default_factory=dict)
    people: dict[str, _Ent] = field(default_factory=dict)
    trips: dict[str, _Ent] = field(default_factory=dict)
    refs: dict[str, tuple[str, _Ent]] = field(default_factory=dict)
    today: date = field(default_factory=date.today)
    adding: dict[str, int] = field(default_factory=dict)  # new items so far

    def __post_init__(self) -> None:
        self.catalog = load_catalog(self.db, self.user.id)
        set_display_currency(self.catalog.currency)
        for uid, name in self.catalog.accounts:
            self.accounts[name.lower()] = _Ent(uid, name)
        for uid, name in self.catalog.people:
            self.people[name.lower()] = _Ent(uid, name)
        rows = self.db.execute(
            select(ExpenseGroup.id, ExpenseGroup.name)
            .outerjoin(ExpenseGroupMember, ExpenseGroupMember.group_id == ExpenseGroup.id)
            .where(or_(ExpenseGroup.created_by == self.user.id, ExpenseGroupMember.user_id == self.user.id))
            .distinct()
        ).all()
        for gid, name in rows:
            self.trips[name.lower()] = _Ent(gid, name)

    # -- lookups ----------------------------------------------------------

    def _pick(self, hint: str | None, pool: dict[str, _Ent]) -> _Ent | None:
        if not hint:
            return None
        match = _match_name(hint, [(e.id, e.name) for e in pool.values()])
        if match is None:
            return None
        return next((e for e in pool.values() if e.id == match[0]), None)

    def account(self, name: str | None, ref: str | None, step: PlanStep, what: str = "account") -> _Ent | None:
        if ref and ref in self.refs and self.refs[ref][0] == "account":
            return self.refs[ref][1]
        if name:
            found = self._pick(name, self.accounts)
            if found is None:
                step.issues.append(f"No {what} named “{name}”.")
            return found
        if len(self.accounts) == 1:
            return next(iter(self.accounts.values()))
        step.issues.append(f"Choose the {what} for this step.")
        return None

    def trip(self, name: str | None, ref: str | None, step: PlanStep) -> _Ent | None:
        if ref and ref in self.refs and self.refs[ref][0] == "trip":
            return self.refs[ref][1]
        if not name:
            return None
        found = self._pick(name, self.trips)
        if found is None:
            step.issues.append(f"No trip named “{name}”. Create it in the same query.")
        return found

    def person(self, name: str) -> _Ent:
        cleaned = " ".join(name.split()).strip()
        found = self._pick(cleaned, self.people)
        if found is not None:
            return found
        title = cleaned.title()[:120]
        if self.execute:
            person = create_person(self.db, self.user.id, PersonCreate(display_name=title))
            ent = _Ent(person.id, person.display_name)
        else:
            ent = _Ent(uuid4(), title, virtual=True)
        self.people[title.lower()] = ent
        return ent

    def _check_room(self, kind: str, step: PlanStep) -> None:
        self.adding[kind] = self.adding.get(kind, 0) + 1
        message = plan.refusal(self.db, self.user.id, kind, adding=self.adding[kind])
        if message:
            step.issues.append(message)

    # -- driver -----------------------------------------------------------

    def run(self, actions: list[PlanAction]) -> list[PlanStep]:
        steps: list[PlanStep] = []
        failed = False
        for index, action in enumerate(actions, start=1):
            step = PlanStep(index=index, type=action.type, summary="")
            if failed:
                step.status = "skipped"
                step.summary = "Skipped because an earlier step failed."
                steps.append(step)
                continue
            try:
                handler = getattr(self, f"_do_{action.type}")
                handler(action, step)
                if self.execute and not step.issues:
                    step.status = "done"
            except AuthError as exc:
                self.db.rollback()
                if self.execute:
                    step.status = "failed"
                    step.summary = step.summary or action.type.replace("_", " ")
                    step.issues.append(exc.message)
                    failed = True
                else:
                    step.issues.append(exc.message)
            if self.execute and step.issues:
                step.status = "failed"
                failed = True
            steps.append(step)
        return steps

    # -- handlers ---------------------------------------------------------

    def _do_create_account(self, a: CreateAccount, step: PlanStep) -> None:
        existing = self.accounts.get(a.name.strip().lower())
        if existing is not None:
            step.summary = f"Use your existing account “{existing.name}”"
            step.warnings.append("That account already exists, so it was not created again.")
            ent = existing
        else:
            opening = a.opening_balance or Decimal("0")
            step.summary = f"Create {a.account_type} account “{a.name.strip()}” ({display_currency()})" + (
                f" with {rs(opening)}" if opening else ""
            )
            if self.execute:
                acc = create_account(
                    self.db,
                    self.user.id,
                    AccountCreate(
                        name=a.name,
                        account_type=a.account_type,
                        opening_balance=opening,
                    ),
                )
                ent = _Ent(acc.id, acc.name)
                step.id = acc.id
            else:
                ent = _Ent(uuid4(), a.name.strip(), virtual=True)
            self.accounts[ent.name.lower()] = ent
        if a.ref:
            self.refs[a.ref] = ("account", ent)

    def _do_create_trip(self, a: CreateTrip, step: PlanStep) -> None:
        members = [m for m in a.members if m.strip() and not is_self(m)]
        existing = self.trips.get(a.name.strip().lower())
        if existing is not None:
            step.summary = f"Use your existing trip “{existing.name}”"
            step.warnings.append("That trip already exists, so it was not created again.")
            ent = existing
        else:
            ents = [self.person(m) for m in members]
            names = ", ".join(e.name for e in ents) or "just you"
            step.summary = f"Create trip “{a.name.strip()}” with {names}"
            fresh = [e.name for e in ents if e.virtual]
            if fresh:
                step.warnings.append(f"New friend(s) will be added: {', '.join(fresh)}.")
            if not self.execute:
                self._check_room("trips", step)
            if self.execute:
                group = create_group(
                    self.db,
                    self.user.id,
                    GroupCreate(name=a.name, group_type="trip", member_person_ids=[e.id for e in ents]),
                )
                ent = _Ent(group.id, group.name)
                step.id = group.id
            else:
                ent = _Ent(uuid4(), a.name.strip(), virtual=True)
            self.trips[ent.name.lower()] = ent
        if a.ref:
            self.refs[a.ref] = ("trip", ent)

    def _split_lines(self, a: AddTransaction, step: PlanStep) -> tuple[list[SplitLine], list[_Ent | None]]:
        """Turn the model's parts into split lines. `None` in the entity list means "you"."""
        lines: list[SplitLine] = []
        owners: list[_Ent | None] = []
        if a.split is None:
            return lines, owners
        if not a.split.parts:
            step.issues.append("Say who the bill is split with.")
            return lines, owners
        seen: set[UUID | None] = set()
        for part in a.split.parts:
            ent = None if is_self(part.person) else self.person(part.person)
            key = ent.id if ent else None
            if key in seen:
                step.issues.append(f"{part.person} is listed twice in the split.")
                continue
            seen.add(key)
            data: dict = {"person_id": ent.id if ent else None}
            if part.percent is not None:
                data["percent"] = part.percent
            if part.amount is not None:
                data["amount"] = part.amount
            if part.shares is not None:
                data["shares"] = part.shares
            lines.append(SplitLine(**data))
            owners.append(ent)
        return lines, owners

    def _do_add_transaction(self, a: AddTransaction, step: PlanStep) -> None:
        account = self.account(a.account, a.account_ref, step)
        group = self.trip(a.trip, a.trip_ref, step)
        category = resolve_category(a.category, self.catalog.categories, a.kind) if a.category else None
        if a.category and category is None:
            step.warnings.append(f"No category named “{a.category}”, so it is saved without one.")
        occurred = a.occurred_on or self.today
        label = a.note or a.merchant or ("Income" if a.kind == "income" else "Expense")
        amount = Decimal(a.amount).quantize(Decimal("0.01"))

        if a.kind == "income":
            if a.split:
                step.warnings.append("Income cannot be split, so the split was ignored.")
            step.summary = f"Add income {rs(amount)} “{label}”" + (f" to {account.name}" if account else "")
            if self.execute and account and not step.issues:
                txn = create_transaction(
                    self.db,
                    self.user.id,
                    TransactionCreate(
                        txn_type="income",
                        account_id=account.id,
                        category_id=category[0] if category else None,
                        amount=amount,
                        occurred_on=occurred,
                        note=a.note,
                        merchant=a.merchant,
                    ),
                )
                step.id = txn.id
            return

        lines, owners = self._split_lines(a, step)
        mode = a.split.mode if a.split else "exact"
        shares: list[Decimal] | None = None
        if lines:
            try:
                prepared = resolve_splits(self.user.id, amount, mode, lines)
                shares = [Decimal(p["amount"]) for p in prepared]
            except AuthError as exc:
                step.issues.append(exc.message)
        if shares is not None:
            for owner, share in zip(owners, shares):
                step.split.append(
                    SplitLinePreview(
                        name="You" if owner is None else owner.name,
                        amount=share,
                        is_you=owner is None,
                        is_new_friend=bool(owner and owner.virtual),
                    )
                )
            fresh = [o.name for o in owners if o is not None and o.virtual]
            if fresh:
                step.warnings.append(f"New friend(s) will be added: {', '.join(fresh)}.")

        where = f" in trip “{group.name}”" if group else ""
        on = f" on {account.name}" if account else ""
        cat = f" ({category[1]})" if category else ""
        payer_self = is_self(a.paid_by)

        if not payer_self:
            payer = self.person(a.paid_by)
            if a.split is None:
                step.issues.append(f"Say how it is split so we know your share of what {payer.name} paid.")
                step.summary = f"{payer.name} paid {rs(amount)} for “{label}”"
                return
            mine = next((s for o, s in zip(owners, shares or []) if o is None), None)
            step.summary = f"{payer.name} paid {rs(amount)} for “{label}”{where}"
            if mine is None:
                if shares is not None:
                    step.issues.append("You are not part of this split, so there is nothing to record for you.")
                return
            step.summary += f". You owe {payer.name} {rs(mine)}"
            step.warnings.append(
                f"{payer.name} paid, so only your share is saved (as what you owe them)."
                + (" It will not show in the trip's spending total." if group else "")
            )
            if payer.virtual:
                step.warnings.append(f"New friend will be added: {payer.name}.")
            if self.execute and not step.issues:
                iou = create_iou(
                    self.db,
                    self.user.id,
                    IouCreate(
                        person_id=payer.id,
                        direction="i_owe",
                        amount=mine,
                        note=f"{label} (paid by {payer.name})",
                    ),
                )
                step.id = iou.id
            return

        split_text = ""
        if shares is not None:
            split_text = f", split {len(shares)} ways"
        step.summary = f"Add expense {rs(amount)} “{label}”{cat}{on}{where}{split_text}"
        if self.execute and account and not step.issues:
            txn = create_expense_v2(
                self.db,
                self.user.id,
                ExpenseCreateV2(
                    account_id=account.id,
                    category_id=category[0] if category else None,
                    amount=amount,
                    occurred_on=occurred,
                    note=a.note,
                    merchant=a.merchant,
                    group_id=group.id if group else None,
                    split_mode=mode,
                    splits=lines,
                    payer_person_ids=[],
                ),
            )
            remember_category(self.db, self.user.id, txn.merchant, txn.category_id)
            step.id = txn.id

    def _do_add_transfer(self, a: AddTransfer, step: PlanStep) -> None:
        src = self.account(a.from_account, a.from_account_ref, step, "account to move money from")
        dst = self.account(a.to_account, a.to_account_ref, step, "account to move money to")
        if src and dst and src.id == dst.id:
            step.issues.append("Transfer accounts must be different.")
        step.summary = (
            f"Transfer {rs(a.amount)} from {src.name if src else '?'} to {dst.name if dst else '?'}"
        )
        if self.execute and src and dst and not step.issues:
            txn = create_transfer(
                self.db,
                self.user.id,
                TransferCreate(
                    from_account_id=src.id,
                    to_account_id=dst.id,
                    amount=a.amount,
                    occurred_on=a.occurred_on or self.today,
                    note=a.note,
                ),
            )
            step.id = txn.id

    def _do_add_iou(self, a: AddIou, step: PlanStep) -> None:
        person = self.person(a.person)
        if a.direction == "they_owe":
            step.summary = f"{person.name} owes you {rs(a.amount)}"
        else:
            step.summary = f"You owe {person.name} {rs(a.amount)}"
        if person.virtual:
            step.warnings.append(f"New friend will be added: {person.name}.")
        if self.execute:
            iou = create_iou(
                self.db,
                self.user.id,
                IouCreate(person_id=person.id, direction=a.direction, amount=a.amount, note=a.note),
            )
            step.id = iou.id

    def _do_add_recurring(self, a: AddRecurring, step: PlanStep) -> None:
        account = self.account(a.account, a.account_ref, step)
        category = resolve_category(a.category, self.catalog.categories, a.kind) if a.category else None
        if a.category and category is None:
            step.warnings.append(f"No category named “{a.category}”, so it is saved without one.")
        if a.split:
            step.warnings.append("Splits are not supported on repeating entries yet, so it is saved without the split.")
        if a.reminder_days_before is not None:
            step.warnings.append("Reminders are not supported on repeating entries yet, so none was set.")
        start = a.start_on or (
            _next_day_of_month(self.today, a.day_of_month) if a.day_of_month else self.today
        )
        every = a.frequency if a.interval == 1 else f"every {a.interval} × {a.frequency}"
        label = a.note or a.merchant or "Repeating entry"
        step.summary = f"Repeat {a.kind} {rs(a.amount)} “{label}” {every}, starting {start.isoformat()}"
        if not self.execute:
            self._check_room("recurring", step)
        if self.execute and account and not step.issues:
            rule = create_recurring(
                self.db,
                self.user,
                RecurringCreate(
                    account_id=account.id,
                    category_id=category[0] if category else None,
                    txn_type=a.kind,
                    amount=a.amount,
                    note=a.note,
                    merchant=a.merchant,
                    frequency=a.frequency,
                    interval=a.interval,
                    start_on=start,
                ),
            )
            step.id = rule.id

    def _do_query_transactions(self, a: QueryTransactions, step: PlanStep) -> None:
        f = a.filter
        conditions = [Transaction.user_id == self.user.id, Transaction.txn_type == "expense"]
        parts: list[str] = []
        if f.category:
            cat = resolve_category(f.category, self.catalog.categories, "expense")
            if cat:
                conditions.append(Transaction.category_id == cat[0])
                parts.append(f"on {cat[1]}")
            else:
                like = f"%{f.category.strip()}%"
                conditions.append(or_(Transaction.merchant.ilike(like), Transaction.note.ilike(like)))
                parts.append(f"on “{f.category.strip()}”")
        if f.merchant:
            like = f"%{f.merchant.strip()}%"
            conditions.append(or_(Transaction.merchant.ilike(like), Transaction.note.ilike(like)))
            parts.append(f"at {f.merchant.strip()}")
        if f.with_person:
            person = self._pick(f.with_person, self.people)
            if person is None:
                step.warnings.append(f"No friend named “{f.with_person}”.")
                conditions.append(Transaction.id.is_(None))
            else:
                conditions.append(
                    Transaction.id.in_(
                        select(TransactionSplit.transaction_id).where(TransactionSplit.person_id == person.id)
                    )
                )
                parts.append(f"with {person.name}")
        if f.date_range:
            if f.date_range.from_:
                conditions.append(Transaction.occurred_on >= f.date_range.from_)
            if f.date_range.to:
                conditions.append(Transaction.occurred_on <= f.date_range.to)
            if f.date_range.from_ or f.date_range.to:
                lo = f.date_range.from_.isoformat() if f.date_range.from_ else "the start"
                hi = f.date_range.to.isoformat() if f.date_range.to else "today"
                parts.append(f"from {lo} to {hi}")
        total, count = self.db.execute(
            select(func.coalesce(func.sum(Transaction.amount), 0), func.count()).where(*conditions)
        ).one()
        rows = self.db.scalars(
            select(Transaction)
            .where(*conditions)
            .order_by(Transaction.occurred_on.desc(), Transaction.created_at.desc())
            .limit(10)
        ).all()
        scope = " ".join(parts)
        if a.aggregate == "count":
            step.summary = f"{count} transaction(s){(' ' + scope) if scope else ''}"
        else:
            step.summary = f"You spent {rs(Decimal(total))}{(' ' + scope) if scope else ''} ({count} transaction(s))"
        step.result = {
            "total": str(Decimal(total)),
            "count": int(count),
            "rows": [
                {
                    "date": t.occurred_on.isoformat(),
                    "label": t.merchant or t.note or "Expense",
                    "amount": str(t.amount),
                }
                for t in (rows if a.aggregate == "list" else rows[:5])
            ],
        }
        step.status = "done"


def preview_actions(db: Session, user: User, actions: list[PlanAction]) -> list[PlanStep]:
    """Work out what a plan would do, without touching the database."""
    return _Runner(db, user, execute=False).run(actions)


def _quota_public(db: Session, user_id: UUID) -> QuotaPublic:
    status = ai_quota.quota_status(db, user_id)
    return QuotaPublic(
        enforced=status.enforced,
        limit=status.limit,
        used=status.used,
        remaining=status.remaining,
        window_hours=status.window_hours,
        next_available_at=status.next_available_at,
        slot_free_at=status.slot_free_at,
    )


def build_response(
    db: Session,
    user: User,
    parsed: ParsedPlan,
    *,
    model: str | None = None,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
) -> PlanResponse:
    steps = preview_actions(db, user, parsed.actions)
    is_query = bool(parsed.actions) and all(a.type == "query_transactions" for a in parsed.actions)
    warnings = [f"Ignored: {r}" for r in parsed.rejected]
    return PlanResponse(
        kind="query" if is_query else ("write" if parsed.actions else "empty"),
        steps=steps,
        actions=[a.model_dump(mode="json", by_alias=True, exclude_none=True) for a in parsed.actions],
        deferred=parsed.deferred,
        warnings=warnings,
        can_apply=bool(parsed.actions) and not is_query and not any(s.issues for s in steps),
        quota=_quota_public(db, user.id),
        model=model,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
    )


def _scope_message(db: Session, user_id: UUID, base: str) -> str:
    status = ai_quota.quota_status(db, user_id)
    if not status.enforced:
        return base
    return f"{base} It still counted as one of your {status.limit} AI queries ({status.remaining} left)."


def run_plan_query(db: Session, user: User, text: str) -> PlanResponse:
    """The paid call. One slot is taken first and kept even if the text turns out not to be about money."""
    usage = ai_quota.reserve(db, user.id, query_text=text)
    prompt_tokens = completion_tokens = 0
    try:
        try:
            assert_finance_scope(text)
        except AiScopeError as exc:
            raise AiScopeError(_scope_message(db, user.id, exc.message), status_code=422) from exc

        catalog = load_catalog(db, user.id)
        system = build_system_prompt(catalog, date.today())
        parsed: ParsedPlan | None = None
        last_error: AuthError | None = None
        for _attempt in range(2):  # one retry on an unreadable reply
            reply = chat_json(system, text)
            prompt_tokens += reply.prompt_tokens
            completion_tokens += reply.completion_tokens
            try:
                parsed = parse_plan(reply.content)
            except AiScopeError as exc:
                ai_quota.record_tokens(db, usage, prompt_tokens, completion_tokens)
                raise AiScopeError(_scope_message(db, user.id, exc.message), status_code=422) from exc
            except (AiParseError, ValueError) as exc:
                last_error = exc if isinstance(exc, AuthError) else AiParseError(str(exc), status_code=502)
                continue
            if parsed.actions:
                break
            last_error = AiParseError("Model returned no usable steps.", status_code=502)
            parsed = None
        if parsed is None:
            raise last_error or AiParseError("Model returned no usable steps.", status_code=502)
    except (LlmError, AiParseError) as exc:
        if isinstance(exc, AiScopeError):
            raise
        ai_quota.refund(db, usage)  # our fault, not theirs
        if isinstance(exc, AiParseError):
            raise AiParseError("The AI could not turn that into steps. You were not charged.", status_code=502) from exc
        raise LlmError(f"{exc.message} You were not charged.", status_code=exc.status_code) from exc
    except Exception:
        ai_quota.refund(db, usage)
        raise

    ai_quota.record_tokens(db, usage, prompt_tokens, completion_tokens)
    return build_response(
        db, user, parsed, model=settings.llm_model, prompt_tokens=prompt_tokens, completion_tokens=completion_tokens
    )


def apply_plan(db: Session, user: User, actions: list[PlanAction]) -> PlanApplyResponse:
    if any(a.type == "query_transactions" for a in actions):
        raise AuthError("Questions are answered when you ask them; there is nothing to save.", status_code=400)
    if len(actions) > settings.ai_plan_max_actions:
        raise AuthError(f"A plan can have at most {settings.ai_plan_max_actions} steps.", status_code=400)
    dry = preview_actions(db, user, actions)
    if any(s.issues for s in dry):
        return PlanApplyResponse(steps=dry, applied=0, failed=True)
    steps = _Runner(db, user, execute=True).run(actions)
    applied = sum(1 for s in steps if s.status == "done")
    return PlanApplyResponse(steps=steps, applied=applied, failed=any(s.status == "failed" for s in steps))
