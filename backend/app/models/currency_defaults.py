"""A profile has one currency, set by its country. New money rows pick it up automatically.

The columns still carry a server default of PKR, which is right for old Pakistan profiles but wrong for
everyone else. Rather than remember to pass the currency at every place that creates an account,
transaction, IOU, budget, goal or recurring rule, fill it in here when the row is first inserted.
"""

from __future__ import annotations

from sqlalchemy import event, select

from app.core.countries import currency_for
from app.models.account import Account
from app.models.budget import Budget, SavingsGoal
from app.models.iou import Iou
from app.models.recurring import RecurringRule
from app.models.transaction import Transaction
from app.models.user import User

_OWNER_COLUMN = {
    Account: "user_id",
    Transaction: "user_id",
    Budget: "user_id",
    SavingsGoal: "user_id",
    RecurringRule: "user_id",
    Iou: "owner_user_id",
}


def _fill_currency(owner_attr: str):
    def handler(_mapper, connection, target) -> None:
        if getattr(target, "currency_code", None):
            return
        owner_id = getattr(target, owner_attr, None)
        country = connection.scalar(select(User.country_code).where(User.id == owner_id)) if owner_id else None
        target.currency_code = currency_for(country)

    return handler


for _model, _owner in _OWNER_COLUMN.items():
    event.listen(_model, "before_insert", _fill_currency(_owner))
