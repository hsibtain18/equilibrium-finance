"""Quick-add sheet defaults."""

from datetime import date

from tests.helpers import client, create_account, create_category, register_and_login


def _expense(headers: dict, account_id: str, category_id: str | None) -> None:
    res = client.post(
        "/api/v1/transactions/expenses",
        headers=headers,
        json={
            "account_id": account_id,
            "category_id": category_id,
            "amount": "250.00",
            "occurred_on": date.today().isoformat(),
        },
    )
    assert res.status_code == 201, res.text


def test_quick_defaults_empty_for_new_user() -> None:
    headers = register_and_login()["headers"]
    res = client.get("/api/v1/transactions/quick-defaults", headers=headers)
    assert res.status_code == 200, res.text
    assert res.json() == {"account_id": None, "category_id": None, "recent_category_ids": []}


def test_quick_defaults_use_latest_expense() -> None:
    headers = register_and_login()["headers"]
    cash = create_account(headers, name="Cash")
    bank = create_account(headers, name="HBL", account_type="bank")
    food = create_category(headers, name="Food")
    fuel = create_category(headers, name="Fuel")

    _expense(headers, cash["id"], food["id"])
    _expense(headers, bank["id"], fuel["id"])
    _expense(headers, bank["id"], fuel["id"])

    body = client.get("/api/v1/transactions/quick-defaults", headers=headers).json()
    assert body["account_id"] == bank["id"]
    assert body["category_id"] == fuel["id"]
    assert body["recent_category_ids"] == [fuel["id"], food["id"]]
