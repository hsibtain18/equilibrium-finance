from datetime import date
from unittest.mock import patch

from app.core.config import settings
from tests.helpers import client, create_account, create_category, register_and_login


def _spend(headers, account_id, category_id, amount, on):
    res = client.post(
        "/api/v1/transactions/expenses",
        headers=headers,
        json={"account_id": account_id, "category_id": category_id, "amount": amount, "occurred_on": on},
    )
    assert res.status_code == 201, res.text


@patch.object(settings, "plan_limits_enforce", False)  # fixed past dates, older than the free plan shows
def test_monthly_report_totals_and_comparison() -> None:
    headers = register_and_login()["headers"]
    cash = create_account(headers, name="Cash", opening="50000")
    food = create_category(headers, name="Food")
    fuel = create_category(headers, name="Fuel")
    _spend(headers, cash["id"], food["id"], "300", "2026-03-05")
    _spend(headers, cash["id"], fuel["id"], "100", "2026-03-06")
    _spend(headers, cash["id"], food["id"], "600", "2026-04-02")

    res = client.get("/api/v1/reports/monthly?year=2026&month=4", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert float(body["spent"]) == 600
    assert float(body["previous_spent"]) == 400
    assert body["change_pct"] == 50.0
    names = [c["name"] for c in body["categories"]]
    assert names == ["Food", "Fuel"]
    assert body["categories"][0]["share_pct"] == 100.0
    assert float(body["categories"][1]["amount"]) == 0
    assert float(body["categories"][1]["previous_amount"]) == 100

    empty = client.get("/api/v1/reports/monthly?year=2020&month=1", headers=headers).json()
    assert float(empty["spent"]) == 0 and empty["change_pct"] is None
