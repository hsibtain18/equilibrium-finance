"""Sending the same entry twice, as happens when a reply is lost, saves it once."""

from datetime import date

from tests.helpers import client, create_account, register_and_login

API = "/api/v1"


def test_each_kind_of_entry_is_saved_once_per_key():
    headers = register_and_login()["headers"]
    cash = create_account(headers, name="Cash", opening="1000")
    bank = create_account(headers, name="Bank", opening="0")
    today = date.today().isoformat()
    base = {"account_id": cash["id"], "amount": "100", "occurred_on": today}
    sends = [
        ("/transactions/expenses", {**base, "client_key": "quick"}),
        ("/transactions", {**base, "txn_type": "expense", "client_key": "full"}),
        ("/transactions/expenses/rich", {**base, "client_key": "rich"}),
        ("/transfers", {"from_account_id": cash["id"], "to_account_id": bank["id"], "amount": "100",
                        "occurred_on": today, "client_key": "move"}),
    ]

    for path, body in sends:
        first = client.post(f"{API}{path}", headers=headers, json=body)
        again = client.post(f"{API}{path}", headers=headers, json=body)
        assert first.status_code == 201, first.text
        assert again.json()["id"] == first.json()["id"]

    assert len(client.get(f"{API}/transactions", headers=headers).json()) == 4
    balances = {a["name"]: float(a["balance"]) for a in client.get(f"{API}/accounts", headers=headers).json()}
    assert balances == {"Cash": 600.0, "Bank": 100.0}

    # The same key from someone else is theirs, not a repeat.
    other = register_and_login()["headers"]
    theirs = create_account(other, opening="500")
    res = client.post(
        f"{API}/transactions/expenses", headers=other,
        json={**base, "account_id": theirs["id"], "client_key": "quick"},
    )
    assert res.status_code == 201, res.text
    assert len(client.get(f"{API}/transactions", headers=other).json()) == 1
