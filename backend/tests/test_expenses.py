from datetime import date
from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _setup() -> dict[str, str]:
    email = f"exp-{uuid4().hex[:8]}@example.com"
    password = "CorrectHorseBattery!"
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": "Exp User"},
    )
    token = client.post("/api/v1/auth/login", json={"email": email, "password": password}).json()[
        "access_token"
    ]
    headers = {"Authorization": f"Bearer {token}"}
    account = client.post(
        "/api/v1/accounts",
        headers=headers,
        json={
            "name": "Cash Box",
            "account_type": "cash",
            "opening_balance": "5000.00",
        },
    ).json()
    return {"headers": headers, "account_id": account["id"]}


def test_add_expense_decrements_balance() -> None:
    ctx = _setup()
    headers = ctx["headers"]
    created = client.post(
        "/api/v1/transactions/expenses",
        headers=headers,
        json={
            "account_id": ctx["account_id"],
            "amount": "250.00",
            "occurred_on": date.today().isoformat(),
            "note": "Tea",
            "merchant": "Chai Dhaba",
        },
    )
    assert created.status_code == 201
    assert created.json()["txn_type"] == "expense"
    assert created.json()["amount"] == "250.00"

    accounts = client.get("/api/v1/accounts", headers=headers).json()
    cash = next(item for item in accounts if item["id"] == ctx["account_id"])
    assert cash["balance"] == "4750.00"
