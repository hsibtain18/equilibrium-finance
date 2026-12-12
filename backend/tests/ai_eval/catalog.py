"""Fixed fake catalog for AI parser evaluation (no DB)."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from app.services.ai_parse import Catalog, MemoryEntry

TODAY = date(2026, 12, 10)  # Thursday


def _id(n: int) -> UUID:
    return UUID(int=n)


ACCOUNTS = {
    "Cash": _id(1),
    "HBL Current": _id(2),
    "JazzCash": _id(3),
    "Meezan Savings": _id(4),
}
CATEGORIES = {
    "Food": (_id(11), "expense"),
    "Transport": (_id(12), "expense"),
    "Bills": (_id(13), "expense"),
    "Groceries": (_id(14), "expense"),
    "Shopping": (_id(15), "expense"),
    "Health": (_id(16), "expense"),
    "Salary": (_id(17), "income"),
}
PEOPLE = {
    "Ali Khan": _id(21),
    "Sara": _id(22),
    "Bilal": _id(23),
}
MEMORIES = [
    MemoryEntry(key="imtiaz", display="Imtiaz", category_id=CATEGORIES["Groceries"][0], account_id=ACCOUNTS["HBL Current"]),
]


def make_catalog(with_memory: bool = True) -> Catalog:
    return Catalog(
        accounts=[(uid, name) for name, uid in ACCOUNTS.items()],
        categories=[(uid, name, kind) for name, (uid, kind) in CATEGORIES.items()],
        people=[(uid, name) for name, uid in PEOPLE.items()],
        memories=list(MEMORIES) if with_memory else [],
    )


def names_by_id() -> dict[UUID, str]:
    out: dict[UUID, str] = {uid: name for name, uid in ACCOUNTS.items()}
    out.update({uid: name for name, (uid, _) in CATEGORIES.items()})
    out.update({uid: name for name, uid in PEOPLE.items()})
    return out
