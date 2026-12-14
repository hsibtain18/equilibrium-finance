"""A profile's country and its single currency."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.countries import COUNTRIES, country_of, currency_for, format_money, normalize_country
from app.models.account import Account
from app.models.person import Person
from app.models.transaction import Transaction
from app.models.user import User
from app.services.auth import AuthError


def user_country(db: Session, user_id: UUID) -> str:
    return country_of(db.scalar(select(User.country_code).where(User.id == user_id))).code


def user_currency(db: Session, user_id: UUID) -> str:
    return currency_for(db.scalar(select(User.country_code).where(User.id == user_id)))


def user_money(db: Session, user_id: UUID, amount) -> str:
    return format_money(amount, user_currency(db, user_id))


def require_profile_currency(db: Session, user_id: UUID, code: str | None) -> str:
    """The profile's currency. A different one is refused: a profile never mixes currencies."""
    currency = user_currency(db, user_id)
    if code and code.strip().upper() != currency:
        raise AuthError(
            f"This profile uses {currency} only. Accounts in {code.strip().upper()} cannot be added.",
            status_code=400,
        )
    return currency


def change_country(db: Session, user: User, code: str) -> User:
    """Switch country while the profile holds no money data. Afterwards the currency is locked in."""
    try:
        new_code = normalize_country(code)
    except ValueError as exc:
        raise AuthError(str(exc), status_code=400) from exc
    if new_code == user.country_code:
        return user
    has_data = db.scalar(select(func.count()).select_from(Account).where(Account.user_id == user.id)) or db.scalar(
        select(func.count()).select_from(Transaction).where(Transaction.user_id == user.id)
    )
    if has_data:
        raise AuthError(
            "Your ledger already has data in "
            f"{currency_for(user.country_code)}, so the country can no longer change. "
            "Reset to first login to start over in another country.",
            status_code=409,
        )
    has_friends = db.scalar(
        select(func.count())
        .select_from(Person)
        .where(Person.owner_user_id == user.id, Person.linked_user_id.is_not(None), Person.status == "on_app")
    )
    if has_friends:
        raise AuthError(
            "You are connected to friends who share your country and currency, "
            "so your country can't change.",
            status_code=409,
        )
    user.country_code = new_code
    db.commit()
    db.refresh(user)
    return user


def country_options() -> list[dict[str, str]]:
    return [
        {"code": c.code, "name": c.name, "currency": c.currency, "symbol": c.symbol, "flag": c.flag}
        for c in COUNTRIES.values()
    ]
