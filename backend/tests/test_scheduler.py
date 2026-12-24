"""Recurring payments post on schedule, with a heads-up the day before."""

from datetime import date, timedelta

from app.db.session import SessionLocal
from app.services.scheduler import run_once
from tests.helpers import client, create_account, register_and_login

API = "/api/v1"


def _rule(headers: dict, account_id: str, merchant: str, start: date) -> None:
    res = client.post(
        f"{API}/recurring",
        headers=headers,
        json={"account_id": account_id, "txn_type": "expense", "amount": "500", "merchant": merchant,
              "frequency": "monthly", "start_on": start.isoformat()},
    )
    assert res.status_code == 201, res.text


def test_due_rules_post_once_and_tomorrows_are_announced():
    user = register_and_login()
    headers = user["headers"]
    account = create_account(headers, opening="1000")
    today = date.today()
    _rule(headers, account["id"], "Internet", today)
    _rule(headers, account["id"], "Rent", today + timedelta(days=1))

    with SessionLocal() as db:
        run_once(db, today)
        run_once(db, today)  # running again changes nothing

    rows = client.get(f"{API}/transactions", headers=headers).json()
    assert [t["merchant"] for t in rows] == ["Internet"]
    titles = [n["title"] for n in client.get(f"{API}/notifications", headers=headers).json()]
    assert titles.count("Rent is due tomorrow") == 1
    assert titles.count("1 recurring entry recorded") == 1
