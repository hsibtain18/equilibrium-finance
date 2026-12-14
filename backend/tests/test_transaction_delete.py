"""Deleting a personal transaction restores the account balance; shared ones are refused."""

from datetime import date

from tests.helpers import client, create_account, create_category, register_and_login


def _balance(headers: dict, account_id: str) -> float:
    rows = client.get("/api/v1/accounts", headers=headers).json()
    return float(next(a["balance"] for a in rows if a["id"] == account_id))


def _expense(headers: dict, account_id: str, category_id: str, amount: str = "300") -> dict:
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
    return res.json()


def test_delete_expense_restores_balance() -> None:
    headers = register_and_login()["headers"]
    cash = create_account(headers, name="Cash", opening="1000")
    food = create_category(headers, name="Food")
    txn = _expense(headers, cash["id"], food["id"])
    assert _balance(headers, cash["id"]) == 700

    res = client.delete(f"/api/v1/transactions/{txn['id']}", headers=headers)
    assert res.status_code == 204, res.text
    assert _balance(headers, cash["id"]) == 1000
    assert client.get(f"/api/v1/transactions/{txn['id']}", headers=headers).status_code == 404


def test_delete_transfer_restores_both_accounts() -> None:
    headers = register_and_login()["headers"]
    a = create_account(headers, name="Cash", opening="1000")
    b = create_account(headers, name="Bank", account_type="bank", opening="500")
    res = client.post(
        "/api/v1/transfers",
        headers=headers,
        json={
            "from_account_id": a["id"],
            "to_account_id": b["id"],
            "amount": "200",
            "occurred_on": date.today().isoformat(),
        },
    )
    assert res.status_code == 201, res.text
    assert (_balance(headers, a["id"]), _balance(headers, b["id"])) == (800, 700)

    assert client.delete(f"/api/v1/transactions/{res.json()['id']}", headers=headers).status_code == 204
    assert (_balance(headers, a["id"]), _balance(headers, b["id"])) == (1000, 500)


def test_delete_is_scoped_to_owner() -> None:
    owner = register_and_login()["headers"]
    other = register_and_login()["headers"]
    cash = create_account(owner, name="Cash")
    food = create_category(owner, name="Food")
    txn = _expense(owner, cash["id"], food["id"])
    assert client.delete(f"/api/v1/transactions/{txn['id']}", headers=other).status_code == 404
    assert client.get(f"/api/v1/transactions/{txn['id']}", headers=owner).status_code == 200
