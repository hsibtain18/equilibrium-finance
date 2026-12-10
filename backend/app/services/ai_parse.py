"""Parse free-text money lines into drafts via local Ollama, with a deterministic parser.

Supports expenses, income, transfers between own accounts, IOUs, equal splits,
several transactions per line, Roman Urdu, and remembered merchant choices.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.account import Account
from app.models.category import Category
from app.models.merchant_memory import MerchantMemory
from app.models.person import Person
from app.schemas.ai import AiDraft, ParseExpenseResponse, PersonRef
from app.services.ai_text import (
    CATEGORY_KEYWORDS,
    STOPWORDS,
    Mention,
    blank_spans,
    category_key_for,
    find_amounts,
    find_date,
    find_mentions,
    merchant_key,
    normalize_text,
    pick_amount,
    resolve_category,
    split_segments,
    to_amount,
    tokens,
)
from app.services.auth import AuthError


class AiParseError(AuthError):
    """Reuse AuthError shape for HTTP mapping (message + status_code)."""


class AiScopeError(AiParseError):
    """Text is not a transaction/split — never fall back to heuristic."""


_FINANCE_HINT_RE = re.compile(
    r"\b("
    r"rs\.?|pkr|rupees?|rupay|rupaye|spent|spend|paid|pay|payment|expense|income|salary|tankhwah?|"
    r"bill|split|share|owes?|iou|lent|borrowed?|transfer(?:red)?|moved?|txn|transaction|merchant|"
    r"lunch|dinner|grocer\w*|uber|careem|jazzcash|easypaisa|hbl|petrol|chai|"
    r"received|bought|purchase|refund|tip|rent|kiraya|utilit\w*|"
    r"kharcha?|kharch|diye|diya|udhaa?r|dene|lene|bheje?|hazaa?r|lakh|lac"
    r")\b",
    re.IGNORECASE,
)

OUT_OF_SCOPE_MESSAGE = (
    "Only spending, income, transfers, IOUs, or split lines can be parsed. "
    "Describe a transaction (e.g. \"Nayatel 3500 yesterday\"), not other topics."
)

_TRANSFER_RE = re.compile(r"\b(transfer(?:red)?|moved?|shift(?:ed)?|bheje?|bheja|top(?:ped)?[\s-]*up)\b", re.I)
_INCOME_RE = re.compile(
    r"\b(salary|tankhwah?|income|received|recieved|got\s+paid|refund(?:ed)?|bonus|freelance|earned|"
    r"kamaye?|kamaya|mili|cashback|profit)\b",
    re.I,
)
_SPLIT_RE = re.compile(
    r"\b(split|splitted|share[d]?|divided?|baa?nt\w*|half\s+half|aadha|adha|equally|evenly)\b|\b50\s*/\s*50\b",
    re.I,
)
_THEY_OWE_RES = [
    re.compile(p, re.I)
    for p in (
        r"\bowes?\s+me\b",
        r"\blent\b",
        r"\bne\s+mujhe\b.{0,40}\bdene\b",
        r"\bse\b.{0,30}\blene\b",
        r"\blene\s+(?:hain?|he|hy)\b",
        r"\budhaa?r\s+(?:diya|diye|dia)\b",
    )
]
_I_OWE_RES = [
    re.compile(p, re.I)
    for p in (
        r"\bi\s+owe\b",
        r"\bowe\s+(?!me\b)[a-z]",
        r"\bborrow(?:ed)?\b",
        r"\budhaa?r\s+(?:liya|liye|lia)\b",
        r"\bko\b.{0,40}\bdene\b",
        r"\bdene\s+(?:hain?|he|hy)\b",
    )
]
_IOU_NAME_RES = [
    re.compile(p, re.I)
    for p in (
        r"\b([a-z]{2,})\s+owes?\s+me\b",
        r"\blent\s+([a-z]{2,})\b",
        r"\b([a-z]{2,})\s+ne\s+mujhe\b",
        r"\bowe\s+([a-z]{2,})\b",
        r"\bborrowed\b.{0,20}\bfrom\s+([a-z]{2,})\b",
        r"\b([a-z]{2,})\s+se\b",
        r"\b([a-z]{2,})\s+ko\b",
        r"\bfrom\s+([a-z]{2,})\b",
        r"\bto\s+([a-z]{2,})\b",
    )
]
_PAYER_RES = [
    re.compile(p, re.I)
    for p in (
        r"\b([a-z]{1,})\s+paid\b",
        r"\bpaid\s+by\s+([a-z]{2,})\b",
        r"\b([a-z]{2,})\s+ne\s+(?:diye|diya|pay|paid|bhara|bhare|kiye|kiya)\b",
    )
]
_SELF_WORDS = frozenset({"i", "me", "maine", "mene", "main", "myself", "we"})
_NOT_NAMES = STOPWORDS | frozenset(
    {
        "friends", "family", "everyone", "people", "others", "myself", "them", "him", "her",
        "guys", "colleagues", "team", "office", "dinner", "lunch", "breakfast", "bill", "total",
        "back", "cash", "card", "account", "bank", "who", "what",
    }
) | frozenset(w for words in CATEGORY_KEYWORDS.values() for w in words)


@dataclass(frozen=True)
class MemoryEntry:
    key: str
    display: str
    category_id: UUID | None
    account_id: UUID | None


@dataclass
class Catalog:
    accounts: list[tuple[UUID, str]]
    categories: list[tuple[UUID, str, str]]
    people: list[tuple[UUID, str]] = field(default_factory=list)
    memories: list[MemoryEntry] = field(default_factory=list)


@dataclass
class RawItem:
    kind: str = "expense"
    amount: Decimal | None = None
    occurred_on: date | None = None
    merchant: str | None = None
    note: str | None = None
    account_hint: str | None = None
    to_account_hint: str | None = None
    category_hint: str | None = None
    people: list[str] = field(default_factory=list)
    split: bool = False
    payer: str | None = None  # None = me
    iou_direction: str | None = None
    person_name: str | None = None
    confidence: float = 0.5
    warnings: list[str] = field(default_factory=list)
    segment: str | None = None


def load_catalog(db: Session, user_id: UUID) -> Catalog:
    accounts = db.scalars(select(Account).where(Account.user_id == user_id).order_by(Account.name)).all()
    categories = db.scalars(select(Category).where(Category.user_id == user_id).order_by(Category.name)).all()
    people = db.scalars(
        select(Person).where(Person.owner_user_id == user_id).order_by(Person.display_name)
    ).all()
    memories = db.scalars(select(MerchantMemory).where(MerchantMemory.user_id == user_id)).all()
    return Catalog(
        accounts=[(a.id, a.name) for a in accounts],
        categories=[(c.id, c.name, c.kind) for c in categories],
        people=[(p.id, p.display_name) for p in people],
        memories=[
            MemoryEntry(key=m.merchant_key, display=m.merchant_display, category_id=m.category_id, account_id=m.account_id)
            for m in memories
        ],
    )


def looks_like_finance_text(text: str) -> bool:
    if _FINANCE_HINT_RE.search(text):
        return True
    return any(a.value >= Decimal("1") for a in find_amounts(normalize_text(text)))


def assert_finance_scope(text: str) -> None:
    if not looks_like_finance_text(text):
        raise AiScopeError(OUT_OF_SCOPE_MESSAGE, status_code=422)


# ---------------------------------------------------------------------------
# Deterministic parser
# ---------------------------------------------------------------------------


def _iou_direction(lowered: str) -> str | None:
    if any(p.search(lowered) for p in _THEY_OWE_RES):
        return "they_owe"
    if any(p.search(lowered) for p in _I_OWE_RES):
        return "i_owe"
    return None


def _neighbour_words(text: str, mention: Mention) -> tuple[str, str]:
    before = re.findall(r"[a-z]+", text[: mention.start].lower())
    after = re.findall(r"[a-z]+", text[mention.end :].lower())
    return (before[-1] if before else ""), (after[0] if after else "")


def _transfer_accounts(
    text: str, lowered: str, accounts: list[Mention]
) -> tuple[Mention | None, Mention | None] | None:
    has_keyword = bool(_TRANSFER_RE.search(lowered))
    if not has_keyword and len(accounts) < 2:
        return None
    if not has_keyword and not re.search(r"\b(to|into|mein|me|se|from)\b", lowered):
        return None
    from_acc: Mention | None = None
    to_acc: Mention | None = None
    for mention in accounts:
        prev, nxt = _neighbour_words(text, mention)
        if from_acc is None and (prev == "from" or nxt in {"se", "say"}):
            from_acc = mention
        elif to_acc is None and (prev in {"to", "into", "in"} or nxt in {"mein", "me", "main", "ko"}):
            to_acc = mention
    rest = [m for m in accounts if m is not from_acc and m is not to_acc]
    if from_acc is None and rest:
        from_acc = rest.pop(0)
    if to_acc is None and rest:
        to_acc = rest.pop(0)
    return from_acc, to_acc


def _is_name_token(word: str) -> bool:
    return word.isalpha() and len(word) >= 2 and word.lower() not in _NOT_NAMES


def _unknown_split_names(text: str, known_spans: list[tuple[int, int]]) -> list[str]:
    toks = tokens(text)
    found: list[str] = []

    def free(start: int) -> bool:
        return not any(s <= start < e for s, e in known_spans)

    for idx, (word, start, _) in enumerate(toks):
        lowered = word.lower()
        if lowered in {"with", "between"}:
            for nxt, nstart, _ in toks[idx + 1 :]:
                if nxt == "," or nxt.lower() in {"and", "aur", "me", "myself"}:
                    continue
                if not free(nstart):
                    continue
                if not _is_name_token(nxt):
                    break
                found.append(nxt)
        elif lowered in {"sath", "saath"}:
            back = idx - 1
            while back >= 0 and toks[back][0].lower() in {"ke", "k", "kay"}:
                back -= 1
            while back >= 0:
                prev, pstart, _ = toks[back]
                if prev == "," or prev.lower() in {"and", "aur"}:
                    back -= 1
                    continue
                if not free(pstart):
                    back -= 1
                    continue
                if not _is_name_token(prev):
                    break
                found.append(prev)
                back -= 1
    return list(dict.fromkeys(n.title() for n in found))


def _iou_name(text: str) -> str | None:
    for pattern in _IOU_NAME_RES:
        for match in pattern.finditer(text):
            name = match.group(1)
            if _is_name_token(name):
                return name.title()
    return None


def _payer_name(text: str, candidates: list[str]) -> str | None:
    """Return a person name if someone other than me paid; None means I paid."""
    lowered_candidates = {c.lower().split()[0]: c for c in candidates}
    for pattern in _PAYER_RES:
        for match in pattern.finditer(text):
            who = match.group(1).lower()
            if who in _SELF_WORDS:
                return None
            if who in lowered_candidates:
                return lowered_candidates[who]
    return None


def _clean_words(text: str, drop_spans: list[tuple[int, int]], drop_words: set[str]) -> str | None:
    kept: list[str] = []
    for word, start, _ in tokens(text):
        if word == "," or word[0].isdigit():
            continue
        if any(s <= start < e for s, e in drop_spans):
            continue
        lowered = word.lower()
        if lowered in STOPWORDS or lowered in drop_words:
            continue
        kept.append(word)
    cleaned = " ".join(kept).strip(" ,.-")
    return cleaned[:160] or None


def _parse_segment(segment: str, occurred: date, date_spans: list[tuple[int, int]], catalog: Catalog) -> RawItem:
    blanked = blank_spans(segment, date_spans)
    lowered = blanked.lower()
    amounts = find_amounts(blanked)
    chosen = pick_amount(amounts)
    account_mentions = find_mentions(blanked, catalog.accounts)
    account_spans = [(m.start, m.end) for m in account_mentions]
    people_mentions = [
        m for m in find_mentions(blanked, catalog.people)
        if not any(s <= m.start < e for s, e in account_spans)
    ]
    category_mentions = find_mentions(blanked, [(uid, name) for uid, name, _ in catalog.categories])

    item = RawItem(occurred_on=occurred, segment=segment, amount=chosen.value if chosen else None)
    if chosen is None:
        item.warnings.append("Could not detect an amount.")

    drop_spans = [(a.start, a.end) for a in amounts] + account_spans + [(m.start, m.end) for m in people_mentions]
    drop_words: set[str] = set()

    transfer = _transfer_accounts(blanked, lowered, account_mentions)
    iou_direction = _iou_direction(lowered)

    if transfer is not None:
        item.kind = "transfer"
        from_acc, to_acc = transfer
        item.account_hint = from_acc.name if from_acc else None
        item.to_account_hint = to_acc.name if to_acc else None
        item.note = None
    elif iou_direction is not None:
        item.kind = "iou"
        item.iou_direction = iou_direction
        item.person_name = people_mentions[0].name if people_mentions else _iou_name(blanked)
        if item.person_name:
            drop_words.add(item.person_name.lower())
        item.note = _clean_words(blanked, drop_spans, drop_words)
    else:
        is_split = bool(_SPLIT_RE.search(lowered))
        item.kind = "income" if _INCOME_RE.search(lowered) and not is_split else "expense"
        if account_mentions:
            item.account_hint = account_mentions[0].name
        if is_split:
            known = [m.name for m in people_mentions]
            known_first = {n.lower().split()[0] for n in known}
            unknown = [
                n for n in _unknown_split_names(blanked, drop_spans)
                if n.lower() not in known_first
            ]
            item.split = True
            item.people = known + unknown
            item.payer = _payer_name(blanked, item.people)
            drop_words |= {n.lower() for n in unknown}
            if not item.people:
                item.warnings.append("Say who to split with (e.g. \"split with Ali\").")
        if category_mentions:
            item.category_hint = category_mentions[0].name
            drop_spans.append((category_mentions[0].start, category_mentions[0].end))
        else:
            item.category_hint = category_key_for(lowered)
        item.merchant = _clean_words(blanked, drop_spans, drop_words)
        if item.merchant is None and category_mentions:
            item.merchant = category_mentions[0].name

    confidence = 0.4
    if item.amount is not None:
        confidence += 0.3
    if item.merchant or item.person_name or item.kind == "transfer":
        confidence += 0.1
    if item.account_hint or item.category_hint:
        confidence += 0.1
    item.confidence = round(min(confidence, 0.95), 2)
    return item


def heuristic_items(text: str, catalog: Catalog, today: date | None = None) -> list[RawItem]:
    base = today or date.today()
    normalized = normalize_text(text)
    segments = split_segments(normalized)
    dated = [(seg, *find_date(seg, base)) for seg in segments]
    shared = next((d for _, d, _ in dated if d is not None), None)
    return [_parse_segment(seg, d or shared or base, spans, catalog) for seg, d, spans in dated]


# ---------------------------------------------------------------------------
# Resolution: hints → ids, payer conversion, merchant memory
# ---------------------------------------------------------------------------


def _match_name(hint: str | None, items: list[tuple[UUID, str]]) -> tuple[UUID, str] | None:
    if not hint:
        return None
    needle = hint.strip().lower()
    for uid, name in items:
        if name.lower() == needle:
            return uid, name
    mentions = find_mentions(hint, items)
    if len(mentions) == 1:
        return mentions[0].id, mentions[0].name
    starts = [(uid, name) for uid, name in items if name.lower().startswith(needle) or needle.startswith(name.lower())]
    return starts[0] if len(starts) == 1 else None


def _person_ref(name: str, catalog: Catalog) -> PersonRef:
    match = _match_name(name, catalog.people)
    if match:
        return PersonRef(person_id=match[0], name=match[1])
    return PersonRef(person_id=None, name=name.strip().title()[:120])


def _find_memory(merchant: str | None, segment: str | None, memories: list[MemoryEntry]) -> MemoryEntry | None:
    if not memories:
        return None
    key = merchant_key(merchant)
    if key:
        for mem in memories:
            if mem.key == key:
                return mem
    haystack = f" {merchant_key(segment) or ''} "
    hits = [mem for mem in memories if f" {mem.key} " in haystack]
    return max(hits, key=lambda m: len(m.key)) if hits else None


def resolve_item(raw: RawItem, catalog: Catalog) -> AiDraft:
    warnings = list(raw.warnings)
    kind = raw.kind if raw.kind in {"expense", "income", "transfer", "iou"} else "expense"
    amount = raw.amount
    occurred = raw.occurred_on or date.today()
    merchant = raw.merchant
    note = raw.note

    account = _match_name(raw.account_hint, catalog.accounts)
    to_account = _match_name(raw.to_account_hint, catalog.accounts)
    category = (
        resolve_category(raw.category_hint, catalog.categories, kind) if kind in {"expense", "income"} else None
    )

    split_with: list[PersonRef] = []
    person: PersonRef | None = None
    iou_direction = raw.iou_direction

    if kind == "expense" and raw.split and raw.people:
        refs = [_person_ref(n, catalog) for n in raw.people]
        payer_ref = _person_ref(raw.payer, catalog) if raw.payer else None
        if payer_ref is not None:
            kind = "iou"
            iou_direction = "i_owe"
            person = payer_ref
            if amount is not None:
                amount = (amount / (len(refs) + 1)).quantize(Decimal("0.01"))
            note = f"{merchant or 'Shared expense'} (paid by {payer_ref.name})"
            merchant = None
            category = None
            warnings.append(f"{payer_ref.name} paid, so this is saved as what you owe them (your share).")
        else:
            split_with = refs
    if kind == "iou" and person is None:
        if raw.person_name:
            person = _person_ref(raw.person_name, catalog)
        else:
            warnings.append("Who is this IOU with?")
    if kind == "iou" and iou_direction not in {"they_owe", "i_owe"}:
        iou_direction = "they_owe"

    memory_applied = False
    if kind in {"expense", "income"}:
        mem = _find_memory(merchant, raw.segment, catalog.memories)
        if mem is not None:
            valid_categories = {uid for uid, _, _ in catalog.categories}
            valid_accounts = {uid for uid, _ in catalog.accounts}
            if mem.category_id in valid_categories:
                name = next(n for uid, n, _ in catalog.categories if uid == mem.category_id)
                category = (mem.category_id, name)
                memory_applied = True
            if mem.account_id in valid_accounts and raw.account_hint is None:
                name = next(n for uid, n in catalog.accounts if uid == mem.account_id)
                account = (mem.account_id, name)
                memory_applied = True
            if memory_applied:
                warnings.append(f"Used your saved choice for {mem.display}.")

    if account is None and kind in {"expense", "income"} and len(catalog.accounts) == 1:
        account = catalog.accounts[0]
    if kind == "transfer":
        if account is None or to_account is None:
            warnings.append("Pick both accounts for this transfer.")
        elif account[0] == to_account[0]:
            warnings.append("Transfer accounts must be different.")
    if amount is None and "Could not detect an amount." not in warnings:
        warnings.append("Could not detect an amount.")

    return AiDraft(
        kind=kind,
        amount=amount,
        occurred_on=occurred,
        merchant=merchant,
        note=note,
        account_id=account[0] if account else None,
        account_hint=account[1] if account else raw.account_hint,
        to_account_id=to_account[0] if to_account else None,
        to_account_hint=to_account[1] if to_account else raw.to_account_hint,
        category_id=category[0] if category else None,
        category_hint=category[1] if category else raw.category_hint,
        split_with=split_with,
        split_mode="equal" if split_with else None,
        person=person,
        iou_direction=iou_direction if kind == "iou" else None,
        memory_applied=memory_applied,
        confidence=raw.confidence,
        warnings=list(dict.fromkeys(warnings)),
        source_text=raw.segment,
    )


# ---------------------------------------------------------------------------
# Local LLM (Ollama)
# ---------------------------------------------------------------------------


def _build_system_prompt(catalog: Catalog, today: date) -> str:
    accounts = ", ".join(name for _, name in catalog.accounts) or "(none)"
    categories = ", ".join(f"{name} ({kind})" for _, name, kind in catalog.categories) or "(none)"
    people = ", ".join(name for _, name in catalog.people) or "(none)"
    return (
        "You are a ledger parser for Equilibrium Finance. "
        "Your ONLY job is to translate short user text about personal money into transaction drafts. "
        "In scope: expenses, income, transfers between the user's own accounts, IOUs (someone owes the user "
        "or the user owes someone), and splitting a bill with people. Text may be English or Roman Urdu. "
        "Out of scope: questions, chat, science, news, coding, quantum mechanics, general knowledge, or "
        "anything that is not logging money. Never answer or explain out-of-scope topics.\n"
        "Reply with ONLY valid JSON (no markdown):\n"
        '{"relevant":true|false,"rejection_reason":string|null,"items":[{'
        '"kind":"expense|income|transfer|iou","amount":number|null,"occurred_on":"YYYY-MM-DD"|null,'
        '"merchant":string|null,"note":string|null,"account":string|null,"to_account":string|null,'
        '"category":string|null,"people":[string],"split":true|false,"payer":"me"|string|null,'
        '"iou_direction":"they_owe|i_owe"|null,"person":string|null,"confidence":0-1}]}\n'
        "Rules: one item per separate transaction (\"lunch 800 and petrol 3000\" = 2 items). "
        "Roman Urdu: aaj=today, kal=yesterday, parson=2 days ago, hazar=1000, lakh=100000, k=1000, "
        "kharcha=expense, udhaar=loan. transfer = money moved between two of the user's own accounts. "
        "iou = no spending from the user's account (e.g. \"Ali owes me 500\", \"I owe Sara 300\"). "
        "split = an expense shared with people; payer = who paid (\"me\" if the user). "
        "If the text is not about money, set relevant=false, items=[], and give a short rejection_reason. "
        f"Today is {today.isoformat()} ({today.strftime('%A')}). Currency is PKR. "
        f"Known accounts: {accounts}. Known categories: {categories}. Known people: {people}. "
        "Use names from those lists when possible."
    )


def extract_json_object(content: str) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not match:
        raise AiParseError("Model did not return JSON.", status_code=502)
    data = json.loads(match.group(0))
    if not isinstance(data, dict):
        raise AiParseError("Model JSON was not an object.", status_code=502)
    return data


def _llm_raw_items(data: dict[str, Any]) -> list[RawItem]:
    relevant = data.get("relevant", True)
    if isinstance(relevant, str):
        relevant = relevant.strip().lower() not in {"false", "0", "no"}
    if relevant is False:
        reason = str(data.get("rejection_reason") or "").strip() or OUT_OF_SCOPE_MESSAGE
        raise AiScopeError(reason, status_code=422)

    raw_items = data.get("items")
    if not isinstance(raw_items, list):
        raw_items = [data] if "amount" in data else []
    items: list[RawItem] = []
    for entry in raw_items:
        if not isinstance(entry, dict):
            continue
        occurred = None
        if entry.get("occurred_on"):
            try:
                occurred = date.fromisoformat(str(entry["occurred_on"])[:10])
            except ValueError:
                occurred = None
        people = entry.get("people") or []
        payer = entry.get("payer")
        try:
            confidence = max(0.0, min(1.0, float(entry.get("confidence") or 0.6)))
        except (TypeError, ValueError):
            confidence = 0.6
        kind = str(entry.get("kind") or entry.get("txn_type") or "expense").strip().lower()
        items.append(
            RawItem(
                kind=kind if kind in {"expense", "income", "transfer", "iou"} else "expense",
                amount=to_amount(entry["amount"]) if entry.get("amount") not in (None, "") else None,
                occurred_on=occurred,
                merchant=(str(entry["merchant"]).strip()[:160] or None) if entry.get("merchant") else None,
                note=(str(entry["note"]).strip()[:500] or None) if entry.get("note") else None,
                account_hint=entry.get("account") or entry.get("account_hint"),
                to_account_hint=entry.get("to_account"),
                category_hint=entry.get("category") or entry.get("category_hint"),
                people=[str(p).strip() for p in people if str(p).strip()] if isinstance(people, list) else [],
                split=bool(entry.get("split")),
                payer=None if not payer or str(payer).strip().lower() in _SELF_WORDS else str(payer).strip(),
                iou_direction=entry.get("iou_direction"),
                person_name=entry.get("person"),
                confidence=round(confidence, 2),
            )
        )
    return items


def _merge_llm_with_heuristic(llm: list[RawItem], heuristic: list[RawItem], today: date) -> list[RawItem]:
    """Amounts and dates come from the deterministic parser when it found them (small models drift on maths)."""
    if len(llm) != len(heuristic):
        for item in llm:
            item.occurred_on = item.occurred_on or today
        return llm
    for model_item, rule_item in zip(llm, heuristic):
        if rule_item.amount is not None:
            model_item.amount = rule_item.amount
        model_item.occurred_on = rule_item.occurred_on
        model_item.segment = rule_item.segment
        if model_item.kind == "iou" and not model_item.person_name:
            model_item.person_name = rule_item.person_name or (model_item.people[0] if model_item.people else None)
    return llm


def check_llm_reachable(timeout: float | None = None) -> bool:
    if not settings.llm_enabled:
        return False
    seconds = timeout if timeout is not None else min(settings.llm_timeout_seconds, 5.0)
    try:
        with httpx.Client(base_url=settings.llm_base_url, timeout=seconds) as client:
            return client.get("/api/tags").status_code == 200
    except Exception:
        return False


def call_ollama(text: str, system_prompt: str) -> str:
    payload = {
        "model": settings.llm_model,
        "stream": False,
        "format": "json",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": text},
        ],
        "options": {"temperature": 0.1},
    }
    try:
        with httpx.Client(base_url=settings.llm_base_url, timeout=settings.llm_timeout_seconds) as client:
            res = client.post("/api/chat", json=payload)
    except httpx.HTTPError as exc:
        raise AiParseError(f"Local LLM unreachable: {exc}", status_code=503) from exc
    if res.status_code >= 400:
        raise AiParseError(f"Local LLM error ({res.status_code}).", status_code=502)
    content = (res.json().get("message") or {}).get("content")
    if not content:
        raise AiParseError("Local LLM returned an empty response.", status_code=502)
    return str(content)


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------


def parse_text_with_catalog(
    text: str,
    catalog: Catalog,
    *,
    today: date | None = None,
    use_llm: bool | None = None,
) -> ParseExpenseResponse:
    base = today or date.today()
    assert_finance_scope(text)
    rules = heuristic_items(text, catalog, base)
    llm_on = settings.llm_enabled if use_llm is None else use_llm

    if llm_on:
        try:
            content = call_ollama(text, _build_system_prompt(catalog, base))
            llm_items = _llm_raw_items(extract_json_object(content))
            if llm_items:
                merged = _merge_llm_with_heuristic(llm_items, rules, base)
                return ParseExpenseResponse(
                    drafts=[resolve_item(item, catalog) for item in merged],
                    source="llm",
                    raw_text=text,
                    model=settings.llm_model,
                )
        except AiScopeError:
            raise
        except AiParseError:
            if not settings.llm_fallback_heuristic:
                raise
        except Exception as exc:
            if not settings.llm_fallback_heuristic:
                raise AiParseError(f"Local LLM failed: {exc}", status_code=502) from exc
    elif not settings.llm_fallback_heuristic:
        raise AiParseError("AI parse is disabled.", status_code=503)

    drafts = [resolve_item(item, catalog) for item in rules]
    for draft in drafts:
        draft.warnings = list(dict.fromkeys([*draft.warnings, "Used offline heuristic parser."]))
    return ParseExpenseResponse(drafts=drafts, source="heuristic", raw_text=text, model=None)


def parse_expense_text(db: Session, user_id: UUID, text: str) -> ParseExpenseResponse:
    catalog = load_catalog(db, user_id)
    if not catalog.accounts:
        raise AiParseError("Add an account before using AI parse.", status_code=400)
    return parse_text_with_catalog(text, catalog)
