"""Suggested queries (simple, nested, questions) with the JSON each one produces."""

from __future__ import annotations

import calendar
import json
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from uuid import UUID

from sqlalchemy.orm import Session

from app.schemas.ai_plan import SampleQuery
from app.services.ai_parse import load_catalog

_PATH = Path(__file__).resolve().parent.parent / "data" / "ai_sample_queries.json"
_DEFAULT_FRIENDS = ("Ali", "Rehman", "Sara")


@lru_cache(maxsize=1)
def _raw() -> str:
    return _PATH.read_text(encoding="utf-8")


def _escape(value: str) -> str:
    return json.dumps(value)[1:-1]


def _fill(raw: str, values: dict[str, str]) -> str:
    for key, value in values.items():
        raw = raw.replace("{" + key + "}", _escape(value))
    return raw


def sample_values(friends: list[str], account: str | None, today: date) -> dict[str, str]:
    names = [*friends, *_DEFAULT_FRIENDS][:3]
    first_this = today.replace(day=1)
    last_prev = first_this - timedelta(days=1)
    return {
        "friend1": names[0],
        "friend2": names[1],
        "friend3": names[2],
        "account": account or "Cash",
        "yesterday": (today - timedelta(days=1)).isoformat(),
        "month_start": first_this.isoformat(),
        "month_end": today.replace(day=calendar.monthrange(today.year, today.month)[1]).isoformat(),
        "last_month_start": last_prev.replace(day=1).isoformat(),
        "last_month_end": last_prev.isoformat(),
        "last_month_name": last_prev.strftime("%B"),
    }


def render_samples(friends: list[str], account: str | None, today: date | None = None) -> list[SampleQuery]:
    values = sample_values(friends, account, today or date.today())
    return [SampleQuery.model_validate(item) for item in json.loads(_fill(_raw(), values))]


def samples_for_user(db: Session, user_id: UUID) -> list[SampleQuery]:
    catalog = load_catalog(db, user_id)
    friends = [name for _, name in catalog.people]
    account = catalog.accounts[0][1] if catalog.accounts else None
    return render_samples(friends, account)
