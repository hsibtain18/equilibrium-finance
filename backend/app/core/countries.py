"""Countries a profile can be created in. One country means one currency, for the life of the ledger."""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass


@dataclass(frozen=True)
class Country:
    code: str
    name: str
    currency: str
    symbol: str
    flag: str


COUNTRIES: dict[str, Country] = {
    "PK": Country("PK", "Pakistan", "PKR", "Rs", "🇵🇰"),
    "AE": Country("AE", "United Arab Emirates", "AED", "AED", "🇦🇪"),
    "US": Country("US", "United States", "USD", "$", "🇺🇸"),
}
DEFAULT_COUNTRY = "PK"


def normalize_country(code: str | None) -> str:
    """Upper-case a country code; raise ValueError if we do not support it."""
    value = (code or DEFAULT_COUNTRY).strip().upper()
    if value not in COUNTRIES:
        raise ValueError(f"Country must be one of: {', '.join(sorted(COUNTRIES))}")
    return value


def country_of(code: str | None) -> Country:
    """Lenient lookup for stored values: an unknown code falls back to the default country."""
    return COUNTRIES.get((code or "").strip().upper(), COUNTRIES[DEFAULT_COUNTRY])


def currency_for(code: str | None) -> str:
    return country_of(code).currency


def money_prefix(currency: str) -> str:
    """What goes before the number: "Rs ", "AED " or "$"."""
    for country in COUNTRIES.values():
        if country.currency == currency:
            return country.symbol if country.symbol == "$" else f"{country.symbol} "
    return f"{currency} "


def format_money(amount, currency: str) -> str:
    """Plain-text money for replies: Rs 1,200 / AED 1,200 / $1,200."""
    value = float(amount)
    text = f"{value:,.0f}" if value == int(value) else f"{value:,.2f}"
    return f"{money_prefix(currency)}{text}"


# Text builders deep in the AI code (plan summaries, answers, nudges) format money for "the current
# profile". Each entry point sets it once, instead of threading a currency through every call.
_display_currency: ContextVar[str] = ContextVar("display_currency", default=COUNTRIES[DEFAULT_COUNTRY].currency)


def set_display_currency(code: str) -> None:
    _display_currency.set(code)


def display_money(amount) -> str:
    return format_money(amount, _display_currency.get())


def display_currency() -> str:
    return _display_currency.get()
