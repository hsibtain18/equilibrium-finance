"""Budget alerts: one notification per level and month, not one per expense."""

from datetime import date

from tests.helpers import client, create_account, create_category, register_and_login


def _spend(headers: dict, account_id: str, category_id: str, amount: str) -> None:
    res = client.post(
        "/api/v1/transactions/expenses",
        headers=headers,
        json={
            "account_id": account_id,
            "category_id": category_id,
            "amount": amount,
            "occurred_on": date.today().isoformat(),
        },
    )
    assert res.status_code == 201, res.text


def _budget_alerts(headers: dict) -> list[str]:
    rows = client.get("/api/v1/notifications", headers=headers).json()
    return [r["title"] for r in rows if r["kind"] == "budget"]


def test_budget_alerts_fire_once_per_level() -> None:
    headers = register_and_login()["headers"]
    cash = create_account(headers, name="Cash", opening="100000")
    food = create_category(headers, name="Food")
    today = date.today()
    res = client.post(
        "/api/v1/budgets",
        headers=headers,
        json={"category_id": food["id"], "limit_amount": "1000", "year": today.year, "month": today.month},
    )
    assert res.status_code == 201, res.text

    _spend(headers, cash["id"], food["id"], "500")
    assert _budget_alerts(headers) == []

    _spend(headers, cash["id"], food["id"], "350")  # 85%
    _spend(headers, cash["id"], food["id"], "20")  # still 87%, no second alert
    titles = _budget_alerts(headers)
    assert len(titles) == 1 and "at 80%" in titles[0]

    _spend(headers, cash["id"], food["id"], "200")  # 107%
    _spend(headers, cash["id"], food["id"], "50")
    titles = _budget_alerts(headers)
    assert len(titles) == 2 and any("exceeded" in t for t in titles)
