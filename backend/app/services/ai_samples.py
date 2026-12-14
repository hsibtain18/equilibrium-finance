"""Suggested queries (simple, nested, questions) with the JSON each one produces."""

from __future__ import annotations

import calendar
import json
import re
from datetime import date, timedelta
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.countries import country_of, format_money
from app.schemas.ai_plan import SampleQuery
from app.services.ai_parse import load_catalog
from app.services.profile import user_country

_PATH = Path(__file__).resolve().parent.parent / "data" / "ai_sample_queries.json"
_DEFAULT_FRIENDS_BY_COUNTRY = {
    "PK": ("Ali", "Rehman", "Sara"),
    "AE": ("Omar", "Layla", "Yusuf"),
    "US": ("Jake", "Emily", "Sophia"),
}

# Amounts in the sample file are written for Pakistan (rupees). Other countries get the same
# examples scaled to a believable size in their own currency, so a split still divides cleanly.
_SCALE = {"PK": Decimal("1"), "AE": Decimal("0.03"), "US": Decimal("0.01")}

# Local names dropped into the examples so they read naturally in each country.
_LOCAL = {
    "PK": {"eatery": "Kababjees", "shop": "Khaadi", "wallet": "JazzCash", "bank": "HBL", "bank2": "Meezan", "trip_place": "Skardu"},
    "AE": {"eatery": "Al Mallah", "shop": "Noon", "wallet": "Careem Pay", "bank": "Emirates NBD", "bank2": "Mashreq", "trip_place": "Hatta"},
    "US": {"eatery": "Chipotle", "shop": "Target", "wallet": "Venmo", "bank": "Chase", "bank2": "Ally", "trip_place": "Lake Tahoe"},
}


@lru_cache(maxsize=1)
def _raw() -> str:
    return _PATH.read_text(encoding="utf-8")


def _escape(value: str) -> str:
    return json.dumps(value)[1:-1]


_AMOUNT_TOKEN = re.compile(r"\{([nm])(\d+)\}")


def _scaled(base: str, country: str) -> Decimal:
    value = (Decimal(base) * _SCALE[country]).quantize(Decimal("0.01"))
    return value.quantize(Decimal("1")) if value == value.to_integral_value() else value


def _fill(raw: str, values: dict[str, str], country: str = "PK") -> str:
    """{name} tokens become text; {n5000} a plain scaled amount; {m2000} a scaled amount with currency."""
    currency = country_of(country).currency

    def money(match: re.Match[str]) -> str:
        amount = _scaled(match.group(2), country)
        return format_money(amount, currency) if match.group(1) == "m" else f"{amount:f}"

    raw = _AMOUNT_TOKEN.sub(money, raw)
    for key, value in values.items():
        raw = raw.replace("{" + key + "}", _escape(value))
    return raw


def sample_values(friends: list[str], account: str | None, today: date, country: str = "PK") -> dict[str, str]:
    names = [*friends, *_DEFAULT_FRIENDS_BY_COUNTRY.get(country, _DEFAULT_FRIENDS_BY_COUNTRY["PK"])][:3]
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
        **_LOCAL.get(country, _LOCAL["PK"]),
    }


def render_samples(
    friends: list[str], account: str | None, today: date | None = None, country: str = "PK"
) -> list[SampleQuery]:
    values = sample_values(friends, account, today or date.today(), country)
    return [SampleQuery.model_validate(item) for item in json.loads(_fill(_raw(), values, country))]


def samples_for_user(db: Session, user_id: UUID) -> list[SampleQuery]:
    catalog = load_catalog(db, user_id)
    friends = [name for _, name in catalog.people]
    account = catalog.accounts[0][1] if catalog.accounts else None
    return render_samples(friends, account, country=user_country(db, user_id))
