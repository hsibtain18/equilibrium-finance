"""Transaction search: amount range, category name, date range."""

from datetime import date, timedelta

from tests.helpers import client, create_account, create_category, register_and_login


def _add(headers: dict, account_id: str, category_id: str, amount: str, on: date) -> None:
    res = client.post(
        "/api/v1/transactions/expenses",
        headers=headers,
        json={"account_id": account_id, "category_id": category_id, "amount": amount, "occurred_on": on.isoformat()},
    )
    assert res.status_code == 201, res.text


def test_search_by_amount_category_and_date() -> None:
    headers = register_and_login()["headers"]
    cash = create_account(headers, name="Cash")
    food = create_category(headers, name="Groceries")
    fuel = create_category(headers, name="Petrol")
    today = date.today()
    _add(headers, cash["id"], food["id"], "100", today)
    _add(headers, cash["id"], food["id"], "900", today - timedelta(days=40))
    _add(headers, cash["id"], fuel["id"], "500", today)

    def amounts(**params: str) -> list[float]:
        rows = client.get("/api/v1/transactions", headers=headers, params=params).json()
        return sorted(float(r["amount"]) for r in rows)

    assert amounts(min_amount="200") == [500.0, 900.0]
    assert amounts(max_amount="500") == [100.0, 500.0]
    assert amounts(q="grocer") == [100.0, 900.0]  # matches the category name
    assert amounts(date_from=(today - timedelta(days=30)).isoformat()) == [100.0, 500.0]
    assert amounts(min_amount="150", max_amount="600", q="petrol") == [500.0]
