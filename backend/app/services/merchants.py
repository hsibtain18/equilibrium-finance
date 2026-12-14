"""Merchant search: the user's own merchants first, then the verified directory."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.category import Category
from app.models.merchant_memory import MerchantMemory
from app.models.transaction import Transaction
from app.models.user import User
from app.schemas.assist import CategoryMatch, MerchantSuggestion
from app.services.ai_text import merchant_key
from app.services.merchant_directory import DIRECTORY, DirectoryMerchant
from app.services.profile import user_country

HISTORY_SCAN_LIMIT = 30
# A merchant typed by at least this many different users is suggested to everyone. The
# threshold keeps one person's private names (a tailor, a relative) from leaking to others.
POPULAR_MIN_USERS = 5

# Directory category -> words that identify the same idea in a user's own category names,
# tried in order so the most specific wins (e.g. "Fuel" before falling back to "Transport").
CATEGORY_SYNONYMS: dict[str, tuple[str, ...]] = {
    "Transport": ("transport", "ride", "taxi", "commute", "travel"),
    "Travel": ("travel", "trip", "holiday", "transport"),
    "Food": ("food", "dining", "restaurant", "eating", "takeaway"),
    "Groceries": ("grocer", "supermarket", "food"),
    "Utilities": ("utilit", "bill", "electric"),
    "Mobile": ("mobile", "phone", "telecom", "internet", "utilit", "bill"),
    "Fuel": ("fuel", "petrol", "transport", "car"),
    "Shopping": ("shop", "cloth", "fashion"),
    "Entertainment": ("entertain", "subscri", "stream", "fun", "leisure"),
    "Health": ("health", "medic", "pharma", "doctor"),
}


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

    txns = db.execute(
        select(Transaction.merchant, func.count())
        .where(
            Transaction.user_id == user_id,
            Transaction.merchant.is_not(None),
            _normalised_merchant().like(pattern),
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


def _popular(db: Session, query: str, country: str) -> list[tuple[str, str, int]]:
    """(merchant_key, display, distinct users) for merchants many people in this country have saved."""
    users = func.count(func.distinct(MerchantMemory.user_id))
    return [
        (key, display, n)
        for key, display, n in db.execute(
            select(MerchantMemory.merchant_key, func.max(MerchantMemory.merchant_display), users)
            .join(User, User.id == MerchantMemory.user_id)
            .where(MerchantMemory.merchant_key.like(f"%{query}%"), User.country_code == country)
            .group_by(MerchantMemory.merchant_key)
            .having(users >= POPULAR_MIN_USERS)
            .order_by(users.desc())
            .limit(HISTORY_SCAN_LIMIT)
        ).all()
    ]


def _normalised_merchant():
    return func.trim(func.lower(func.regexp_replace(Transaction.merchant, "[^a-zA-Z0-9]+", " ", "g")))


def match_category(db: Session, user_id: UUID, merchant: str) -> CategoryMatch:
    """Suggest an expense category for a merchant: saved choice, then past expenses, then directory."""
    key = merchant_key(merchant)
    if not key:
        return CategoryMatch()

    categories = {
        c.id: c
        for c in db.scalars(
            select(Category).where(Category.user_id == user_id, Category.kind == "expense")
        ).all()
    }

    memory = db.scalar(
        select(MerchantMemory).where(MerchantMemory.user_id == user_id, MerchantMemory.merchant_key == key)
    )
    if memory and memory.category_id in categories:
        cat = categories[memory.category_id]
        return CategoryMatch(
            category_id=cat.id,
            category_name=cat.name,
            reason="memory",
            confidence="high",
            detail=f"You filed {memory.merchant_display} under {cat.name} before",
        )

    row = db.execute(
        select(Transaction.category_id, func.count().label("n"))
        .where(
            Transaction.user_id == user_id,
            Transaction.txn_type == "expense",
            Transaction.category_id.is_not(None),
            _normalised_merchant() == key,
        )
        .group_by(Transaction.category_id)
        .order_by(func.count().desc())
        .limit(1)
    ).first()
    if row and row.category_id in categories:
        cat = categories[row.category_id]
        times = "once" if row.n == 1 else f"{row.n} times"
        return CategoryMatch(
            category_id=cat.id,
            category_name=cat.name,
            reason="history",
            confidence="high" if row.n > 1 else "medium",
            detail=f"Used for this merchant {times}",
        )

    entry = directory_entry(merchant)
    if entry:
        for word in CATEGORY_SYNONYMS.get(entry.category, (entry.category.lower(),)):
            for cat in categories.values():
                if word in cat.name.lower():
                    return CategoryMatch(
                        category_id=cat.id,
                        category_name=cat.name,
                        reason="directory",
                        confidence="medium",
                        detail=f"{entry.name} is a verified {entry.category.lower()} merchant",
                    )
    return CategoryMatch()


def remember_category(db: Session, user_id: UUID, merchant: str | None, category_id: UUID | None) -> None:
    """Record the category the user chose for a merchant so Smart match prefers it next time."""
    key = merchant_key(merchant)
    if not key or category_id is None:
        return
    memory = db.scalar(
        select(MerchantMemory).where(MerchantMemory.user_id == user_id, MerchantMemory.merchant_key == key)
    )
    display = (merchant or "").strip()[:160]
    if memory is None:
        db.add(
            MerchantMemory(
                user_id=user_id, merchant_key=key, merchant_display=display, category_id=category_id, use_count=1
            )
        )
    else:
        memory.merchant_display = display
        memory.category_id = category_id
        memory.use_count = (memory.use_count or 0) + 1
    db.commit()


def search_merchants(db: Session, user_id: UUID, q: str, limit: int = 8) -> list[MerchantSuggestion]:
    query = merchant_key(q)
    if not query:
        return []
    country = user_country(db, user_id)  # a profile only sees its own country's merchants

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
        if not entry.available_in(country):
            continue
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

    for key, display, users in _popular(db, query, country):
        if key in seen or directory_entry(display):
            continue
        score = _match_score(query, [key])
        if not score:
            continue
        seen.add(key)
        ranked.append(
            (score, 0, MerchantSuggestion(name=display, verified=False, source="popular", use_count=users))
        )

    ranked.sort(key=lambda item: (-item[0], -item[1], item[2].name.lower()))
    return [item[2] for item in ranked[:limit]]
