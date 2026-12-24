"""Partial updates. A field left out stays as it is."""

from __future__ import annotations

from decimal import Decimal

from uuid import UUID

from pydantic import BaseModel, Field, field_validator


def _required_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("this can't be empty")
    return cleaned


class AccountUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    account_type: str | None = None
    balance: Decimal | None = Field(default=None, max_digits=14, decimal_places=2)

    _name = field_validator("name")(_required_text)

    @field_validator("account_type")
    @classmethod
    def _type(cls, value: str | None) -> str | None:
        if value is not None and value not in {"cash", "bank", "wallet", "credit"}:
            raise ValueError("account_type must be cash, bank, wallet or credit")
        return value


class CategoryUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    icon: str | None = Field(default=None, max_length=40)

    _name = field_validator("name")(_required_text)


class BudgetUpdate(BaseModel):
    limit_amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)


class GroupUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=160)
    group_type: str | None = None

    _name = field_validator("name")(_required_text)

    @field_validator("group_type")
    @classmethod
    def _type(cls, value: str | None) -> str | None:
        if value is not None and value not in {"trip", "household", "group"}:
            raise ValueError("group_type must be trip, household, or group")
        return value


class GroupMembersAdd(BaseModel):
    person_ids: list[UUID] = Field(min_length=1, max_length=50)


class PersonUpdate(BaseModel):
    display_name: str | None = Field(default=None, max_length=120)
    email: str | None = Field(default=None, max_length=320)
    phone: str | None = Field(default=None, max_length=32)

    _name = field_validator("display_name")(_required_text)


class IouUpdate(BaseModel):
    amount: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)
    direction: str | None = None
    note: str | None = Field(default=None, max_length=500)

    @field_validator("direction")
    @classmethod
    def _direction(cls, value: str | None) -> str | None:
        if value is not None and value not in {"they_owe", "i_owe"}:
            raise ValueError("direction must be they_owe or i_owe")
        return value
