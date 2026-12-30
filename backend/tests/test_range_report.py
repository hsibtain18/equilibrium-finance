"""Reports over any span of days."""

from unittest.mock import patch

from app.core.config import settings
from tests.helpers import client, create_account, register_and_login

API = "/api/v1"


@patch.object(settings, "plan_limits_enforce", False)  # fixed past dates, older than the free plan shows
def test_range_report_totals_each_month_including_empty_ones_and_both_end_days():
    headers = register_and_login()["headers"]
    account = create_account(headers)
    for kind, amount, day in (
        ("expense", "100", "2026-01-15"),
        ("expense", "300", "2026-03-31"),
        ("income", "900", "2026-03-01"),
        ("expense", "999", "2026-04-01"),
    ):
        res = client.post(
            f"{API}/transactions", headers=headers,
            json={"account_id": account["id"], "txn_type": kind, "amount": amount, "occurred_on": day},
        )
        assert res.status_code == 201, res.text

    res = client.get(f"{API}/reports/range?date_from=2026-01-15&date_to=2026-03-31", headers=headers)

    assert res.status_code == 200, res.text
    body = res.json()
    assert (float(body["spent"]), float(body["income"]), float(body["net"])) == (400, 900, 500)
    assert [(m["month"], float(m["spent"])) for m in body["months"]] == [
        ("2026-01", 100), ("2026-02", 0), ("2026-03", 300),
    ]
    assert float(body["categories"][0]["amount"]) == 400
    backwards = client.get(f"{API}/reports/range?date_from=2026-02-01&date_to=2026-01-01", headers=headers)
    assert backwards.status_code == 422
