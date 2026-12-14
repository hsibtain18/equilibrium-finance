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
    assert res.json() == {"account_id": None, "category_id": None, "recent_category_ids": [], "recent_expenses": []}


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


def test_quick_defaults_offer_distinct_repeats() -> None:
    headers = register_and_login()["headers"]
    cash = create_account(headers, name="Cash")
    food = create_category(headers, name="Food")
    for merchant, amount in [("Imtiaz", "900"), ("Imtiaz", "900"), ("Tea", "120"), (None, "50")]:
        res = client.post(
            "/api/v1/transactions/expenses",
            headers=headers,
            json={
                "account_id": cash["id"],
                "category_id": food["id"],
                "amount": amount,
                "merchant": merchant,
                "occurred_on": date.today().isoformat(),
            },
        )
        assert res.status_code == 201, res.text

    repeats = client.get("/api/v1/transactions/quick-defaults", headers=headers).json()["recent_expenses"]
    assert [(r["merchant"], float(r["amount"])) for r in repeats] == [("Tea", 120.0), ("Imtiaz", 900.0)]
    assert repeats[0]["account_id"] == cash["id"]
