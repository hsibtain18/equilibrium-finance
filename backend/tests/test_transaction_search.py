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


def test_pages_cover_every_match_and_totals_count_them_all() -> None:
    headers = register_and_login()["headers"]
    cash = create_account(headers, name="Cash")
    food = create_category(headers, name="Groceries")
    today = date.today()
    for n in range(7):
        _add(headers, cash["id"], food["id"], str(n + 1), today)  # same day, so ties need a stable order
    client.post(
        "/api/v1/transactions",
        headers=headers,
        json={"account_id": cash["id"], "txn_type": "income", "amount": "100", "occurred_on": today.isoformat()},
    ).raise_for_status()

    seen: list[str] = []
    for offset in (0, 3, 6):
        page = client.get("/api/v1/transactions", headers=headers, params={"limit": 3, "offset": offset}).json()
        seen += [r["id"] for r in page]
    assert len(seen) == len(set(seen)) == 8

    totals = client.get("/api/v1/transactions/totals", headers=headers).json()
    assert totals["count"] == 8 and float(totals["net"]) == 72.0
    only = client.get("/api/v1/transactions/totals", headers=headers, params={"q": "grocer", "min_amount": "6"}).json()
    assert only["count"] == 2 and float(only["net"]) == -13.0
    none = client.get("/api/v1/transactions/totals", headers=register_and_login()["headers"]).json()
    assert none["count"] == 0 and float(none["net"]) == 0
