"""Merchant search: the user's own merchants first, then the verified directory."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.merchant_memory import MerchantMemory
from app.models.transaction import Transaction
from app.schemas.assist import MerchantSuggestion
from app.services.ai_text import merchant_key
from app.services.merchant_directory import DIRECTORY, DirectoryMerchant

HISTORY_SCAN_LIMIT = 30


def _match_score(query: str, keys: list[str]) -> int:
    """3 = starts with query, 2 = a word starts with it, 1 = contains it, 0 = no match."""
    best = 0
    for key in keys:
        if key.startswith(query):
            return 3
        if any(word.startswith(query) for word in key.split()):
            best = max(best, 2)
        elif query in key:
            best = max(best, 1)
    return best


def _directory_keys(entry: DirectoryMerchant) -> list[str]:
    keys = [merchant_key(entry.name)] + [merchant_key(a) for a in entry.aliases]
    return [k for k in keys if k]


_DIRECTORY_INDEX: dict[str, DirectoryMerchant] = {}
for _entry in DIRECTORY:
    for _key in _directory_keys(_entry):
        _DIRECTORY_INDEX.setdefault(_key, _entry)


def directory_entry(name: str | None) -> DirectoryMerchant | None:
    """Exact (normalised) lookup of a merchant name or alias in the directory."""
    key = merchant_key(name)
    return _DIRECTORY_INDEX.get(key) if key else None


def _history(db: Session, user_id: UUID, query: str) -> dict[str, tuple[str, int]]:
    """merchant_key -> (display name, times used), from memories and past transactions."""
    found: dict[str, tuple[str, int]] = {}
    pattern = f"%{query}%"  # query is a merchant_key: only [a-z0-9 ], so no LIKE wildcards

    memories = db.execute(
        select(MerchantMemory.merchant_key, MerchantMemory.merchant_display, MerchantMemory.use_count)
        .where(MerchantMemory.user_id == user_id, MerchantMemory.merchant_key.like(pattern))
        .limit(HISTORY_SCAN_LIMIT)
    ).all()
    for key, display, uses in memories:
        found[key] = (display, uses or 1)

    normalised = func.lower(func.regexp_replace(Transaction.merchant, "[^a-zA-Z0-9]+", " ", "g"))
    txns = db.execute(
        select(Transaction.merchant, func.count())
        .where(
            Transaction.user_id == user_id,
            Transaction.merchant.is_not(None),
            normalised.like(pattern),
        )
        .group_by(Transaction.merchant)
        .order_by(func.count().desc())
        .limit(HISTORY_SCAN_LIMIT)
    ).all()
    txn_counts: dict[str, tuple[str, int]] = {}
    for name, count in txns:
        key = merchant_key(name)
        if not key:
            continue
        display, total = txn_counts.get(key, (name.strip(), 0))
        txn_counts[key] = (display, total + count)
    for key, (display, count) in txn_counts.items():
        mem_display, uses = found.get(key, (display, 0))
        found[key] = (mem_display, max(uses, count))
    return found


def search_merchants(db: Session, user_id: UUID, q: str, limit: int = 8) -> list[MerchantSuggestion]:
    query = merchant_key(q)
    if not query:
        return []

    ranked: list[tuple[int, int, MerchantSuggestion]] = []
    seen: set[str] = set()

    for key, (display, uses) in _history(db, user_id, query).items():
        score = _match_score(query, [key])
        if not score:
            continue
        entry = directory_entry(display)
        if entry:
            seen.update(_directory_keys(entry))
        seen.add(key)
        ranked.append(
            (
                score + 10,
                uses,
                MerchantSuggestion(
                    name=entry.name if entry else display,
                    verified=entry is not None,
                    source="history",
                    category_hint=entry.category if entry else None,
                    use_count=uses,
                ),
            )
        )

    for entry in DIRECTORY:
        keys = _directory_keys(entry)
        if any(k in seen for k in keys):
            continue
        score = _match_score(query, keys)
        if not score:
            continue
        seen.update(keys)
        ranked.append(
            (
                score,
                0,
                MerchantSuggestion(
                    name=entry.name, verified=True, source="directory", category_hint=entry.category
                ),
            )
        )

    ranked.sort(key=lambda item: (-item[0], -item[1], item[2].name.lower()))
    return [item[2] for item in ranked[:limit]]
