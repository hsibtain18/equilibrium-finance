"""Parse free-text expense lines via local Ollama, with a heuristic fallback."""

from __future__ import annotations

import json
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.account import Account
from app.models.category import Category
from app.schemas.ai import ExpenseDraft, ParseExpenseResponse
from app.services.auth import AuthError

# Prefer comma-grouped thousands, else a full digit run (avoid matching "350" inside "3500").
_AMOUNT_RE = re.compile(
    r"(?:(?:rs\.?|pkr|rupees?)\s*)?"
    r"([0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]{1,2})?|[0-9]+(?:\.[0-9]{1,2})?)",
    re.IGNORECASE,
)
_RELATIVE_DATES = {
    "today": 0,
    "yesterday": -1,
    "day before yesterday": -2,
    "day before": -2,
}


class AiParseError(AuthError):
    """Reuse AuthError shape for HTTP mapping (message + status_code)."""


class AiScopeError(AiParseError):
    """Text is not a transaction/split — never fall back to heuristic."""


_FINANCE_HINT_RE = re.compile(
    r"\b("
    r"rs\.?|pkr|rupees?|spent|spend|paid|pay|payment|expense|income|salary|"
    r"bill|split|share|owe|iou|transfer|txn|transaction|merchant|"
    r"lunch|dinner|grocer|uber|careem|jazzcash|easypaisa|hbl|"
    r"received|bought|purchase|refund|tip|rent|utility|utilities"
    r")\b",
    re.IGNORECASE,
)

_OUT_OF_SCOPE_MESSAGE = (
    "Only spending, income, transfers, or split lines can be parsed. "
    "Ask about a transaction (e.g. \"Nayatel 3500 yesterday\"), not other topics."
)


def _normalize_amount(raw: str) -> Decimal | None:
    try:
        value = Decimal(raw.replace(",", ""))
    except (InvalidOperation, AttributeError):
        return None
    if value <= 0:
        return None
    return value.quantize(Decimal("0.01"))


def _resolve_relative_date(text: str, today: date | None = None) -> date | None:
    base = today or date.today()
    lowered = text.lower()
    for phrase, offset in sorted(_RELATIVE_DATES.items(), key=lambda item: -len(item[0])):
        if phrase in lowered:
            return base + timedelta(days=offset)
    return None


def _best_name_match(hint: str | None, names: list[tuple[UUID, str]]) -> UUID | None:
    if not hint or not names:
        return None
    needle = hint.strip().lower()
    if not needle:
        return None
    exact = [(uid, name) for uid, name in names if name.lower() == needle]
    if exact:
        return exact[0][0]
    starts = [(uid, name) for uid, name in names if name.lower().startswith(needle) or needle.startswith(name.lower())]
    if len(starts) == 1:
        return starts[0][0]
    contains = [(uid, name) for uid, name in names if needle in name.lower() or name.lower() in needle]
    if len(contains) == 1:
        return contains[0][0]
    return None


def _load_user_catalog(db: Session, user_id: UUID) -> tuple[list[tuple[UUID, str]], list[tuple[UUID, str, str]]]:
    accounts = list(
        db.scalars(select(Account).where(Account.user_id == user_id).order_by(Account.name)).all()
    )
    categories = list(
        db.scalars(select(Category).where(Category.user_id == user_id).order_by(Category.name)).all()
    )
    return (
        [(a.id, a.name) for a in accounts],
        [(c.id, c.name, c.kind) for c in categories],
    )


def heuristic_parse(
    text: str,
    *,
    accounts: list[tuple[UUID, str]],
    categories: list[tuple[UUID, str, str]],
    today: date | None = None,
) -> ExpenseDraft:
    """Deterministic offline parser for short PKR expense lines."""
    warnings: list[str] = []
    amount: Decimal | None = None
    amount_span: tuple[int, int] | None = None
    for match in _AMOUNT_RE.finditer(text):
        parsed = _normalize_amount(match.group(1))
        if parsed is None:
            continue
        # Prefer the largest plausible money token (skip tiny leftovers / years when bigger exists)
        if amount is None or parsed > amount:
            amount = parsed
            amount_span = match.span(1)

    if amount is None:
        warnings.append("Could not detect an amount.")

    occurred = _resolve_relative_date(text, today=today) or (today or date.today())

    scrubbed = text
    for phrase in _RELATIVE_DATES:
        scrubbed = re.sub(re.escape(phrase), " ", scrubbed, flags=re.IGNORECASE)
    scrubbed = re.sub(r"\b(rs\.?|pkr|rupees?|spent|paid|for|at|on|of|a|an|the)\b", " ", scrubbed, flags=re.IGNORECASE)
    if amount_span:
        # Remove the matched amount substring from original then re-scrub lightly
        start, end = amount_span
        scrubbed = (text[:start] + " " + text[end:]).strip()
        for phrase in _RELATIVE_DATES:
            scrubbed = re.sub(re.escape(phrase), " ", scrubbed, flags=re.IGNORECASE)
        scrubbed = re.sub(
            r"\b(rs\.?|pkr|rupees?|spent|paid|for|at|on|of|a|an|the)\b",
            " ",
            scrubbed,
            flags=re.IGNORECASE,
        )
    scrubbed = re.sub(r"\s+", " ", scrubbed).strip(" ,.-")

    merchant = scrubbed[:160] if scrubbed else None
    account_id = None
    account_hint = None
    category_id = None
    category_hint = None

    lowered = text.lower()
    for uid, name in accounts:
        if name.lower() in lowered:
            account_id = uid
            account_hint = name
            break
    expense_cats = [(uid, name) for uid, name, kind in categories if kind == "expense"]
    for uid, name in expense_cats:
        if name.lower() in lowered:
            category_id = uid
            category_hint = name
            break

    confidence = 0.35
    if amount is not None:
        confidence += 0.35
    if merchant:
        confidence += 0.15
    if account_id or category_id:
        confidence += 0.1
    confidence = min(confidence, 0.95)

    return ExpenseDraft(
        txn_type="expense",
        amount=amount,
        occurred_on=occurred,
        merchant=merchant,
        note=None,
        account_id=account_id,
        account_hint=account_hint,
        category_id=category_id,
        category_hint=category_hint,
        confidence=round(confidence, 2),
        warnings=warnings,
    )


def looks_like_finance_text(text: str) -> bool:
    """Cheap gate: money amount and/or finance/split vocabulary."""
    if _FINANCE_HINT_RE.search(text):
        return True
    for match in _AMOUNT_RE.finditer(text):
        parsed = _normalize_amount(match.group(1))
        if parsed is not None and parsed >= Decimal("1"):
            return True
    return False


def assert_finance_scope(text: str) -> None:
    if not looks_like_finance_text(text):
        raise AiScopeError(_OUT_OF_SCOPE_MESSAGE, status_code=422)


def _build_system_prompt(accounts: list[tuple[UUID, str]], categories: list[tuple[UUID, str, str]]) -> str:
    account_lines = ", ".join(name for _, name in accounts) or "(none)"
    category_lines = ", ".join(f"{name} ({kind})" for _, name, kind in categories) or "(none)"
    today = date.today().isoformat()
    return (
        "You are a ledger parser for Equilibrium Finance. "
        "Your ONLY job is to translate short user text about personal money into a transaction or split draft. "
        "In scope: expenses, income, payments, merchants, amounts, dates, accounts, categories, "
        "transfers between own accounts, and splitting a bill with people. "
        "Out of scope: questions, chat, science, news, coding, quantum mechanics, general knowledge, "
        "or anything that is not logging or splitting a transaction. "
        "Never answer out-of-scope questions. Never explain topics. Never role-play. "
        "Reply with ONLY valid JSON (no markdown) using this schema:\n"
        "{"
        '"relevant":true|false,'
        '"txn_type":"expense|income",'
        '"amount":number|null,'
        '"occurred_on":"YYYY-MM-DD"|null,'
        '"merchant":string|null,'
        '"note":string|null,'
        '"account_hint":string|null,'
        '"category_hint":string|null,'
        '"confidence":0-1,'
        '"rejection_reason":string|null'
        "}\n"
        "If the text is not clearly about a transaction or split, set relevant=false, "
        "null out money fields, confidence=0, and put a short rejection_reason. "
        f"Today is {today}. Currency is PKR. Prefer expense unless clearly income/salary. "
        f"Known accounts: {account_lines}. Known categories: {category_lines}. "
        "Use account_hint/category_hint names from those lists when possible. "
        "Resolve yesterday/today to absolute dates."
    )


def _extract_json_object(content: str) -> dict[str, Any]:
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


def _draft_from_llm_payload(
    data: dict[str, Any],
    *,
    accounts: list[tuple[UUID, str]],
    categories: list[tuple[UUID, str, str]],
) -> ExpenseDraft:
    relevant = data.get("relevant", True)
    if isinstance(relevant, str):
        relevant = relevant.strip().lower() not in {"false", "0", "no"}
    if relevant is False:
        reason = str(data.get("rejection_reason") or "").strip() or _OUT_OF_SCOPE_MESSAGE
        raise AiScopeError(reason, status_code=422)

    warnings: list[str] = []
    amount = None
    raw_amount = data.get("amount")
    if raw_amount is not None and raw_amount != "":
        try:
            amount = _normalize_amount(str(raw_amount))
        except Exception:
            amount = None
        if amount is None:
            warnings.append("Model amount was invalid.")

    occurred_on = None
    raw_date = data.get("occurred_on")
    if raw_date:
        try:
            occurred_on = date.fromisoformat(str(raw_date)[:10])
        except ValueError:
            warnings.append("Model date was invalid.")
    if occurred_on is None:
        occurred_on = date.today()

    txn_type = str(data.get("txn_type") or "expense").strip().lower()
    if txn_type not in {"expense", "income"}:
        txn_type = "expense"
        warnings.append("Assumed expense.")

    account_hint = data.get("account_hint")
    category_hint = data.get("category_hint")
    account_hint_s = str(account_hint).strip() if account_hint else None
    category_hint_s = str(category_hint).strip() if category_hint else None

    account_id = _best_name_match(account_hint_s, accounts)
    cat_pairs = [(uid, name) for uid, name, kind in categories if kind == txn_type or kind == "expense"]
    category_id = _best_name_match(category_hint_s, cat_pairs)

    try:
        confidence = float(data.get("confidence") or 0.6)
    except (TypeError, ValueError):
        confidence = 0.6
    confidence = max(0.0, min(1.0, confidence))

    merchant = data.get("merchant")
    note = data.get("note")
    if amount is None:
        warnings.append("Could not detect an amount.")

    return ExpenseDraft(
        txn_type=txn_type,
        amount=amount,
        occurred_on=occurred_on,
        merchant=str(merchant).strip()[:160] if merchant else None,
        note=str(note).strip()[:500] if note else None,
        account_id=account_id,
        account_hint=account_hint_s,
        category_id=category_id,
        category_hint=category_hint_s,
        confidence=round(confidence, 2),
        warnings=warnings,
    )


def check_llm_reachable(timeout: float | None = None) -> bool:
    if not settings.llm_enabled:
        return False
    seconds = timeout if timeout is not None else min(settings.llm_timeout_seconds, 5.0)
    try:
        with httpx.Client(base_url=settings.llm_base_url, timeout=seconds) as client:
            res = client.get("/api/tags")
            return res.status_code == 200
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
    body = res.json()
    content = (body.get("message") or {}).get("content")
    if not content:
        raise AiParseError("Local LLM returned an empty response.", status_code=502)
    return str(content)


def parse_expense_text(db: Session, user_id: UUID, text: str) -> ParseExpenseResponse:
    accounts, categories = _load_user_catalog(db, user_id)
    if not accounts:
        raise AiParseError("Add an account before using AI parse.", status_code=400)

    # Hard gate before LLM/heuristic so chat/science prompts never become fake drafts.
    assert_finance_scope(text)

    if settings.llm_enabled:
        try:
            system = _build_system_prompt(accounts, categories)
            content = call_ollama(text, system)
            data = _extract_json_object(content)
            draft = _draft_from_llm_payload(data, accounts=accounts, categories=categories)
            if draft.account_id is None and len(accounts) == 1:
                draft.account_id = accounts[0][0]
                draft.account_hint = accounts[0][1]
            return ParseExpenseResponse(
                draft=draft,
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

    if not settings.llm_fallback_heuristic and not settings.llm_enabled:
        raise AiParseError("AI parse is disabled.", status_code=503)

    draft = heuristic_parse(text, accounts=accounts, categories=categories)
    if draft.account_id is None and len(accounts) == 1:
        draft.account_id = accounts[0][0]
        draft.account_hint = accounts[0][1]
    if draft.warnings:
        draft.warnings = list(dict.fromkeys([*draft.warnings, "Used offline heuristic parser."]))
    else:
        draft.warnings = ["Used offline heuristic parser."]
    return ParseExpenseResponse(
        draft=draft,
        source="heuristic",
        raw_text=text,
        model=None,
    )
