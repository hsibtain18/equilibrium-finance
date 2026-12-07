from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _auth_headers() -> dict[str, str]:
    email = f"acct-{uuid4().hex[:8]}@example.com"
    password = "CorrectHorseBattery!"
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": "Acct User"},
    )
    login = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_create_account() -> None:
    headers = _auth_headers()
    created = client.post(
        "/api/v1/accounts",
        headers=headers,
        json={
            "name": "NayaPay",
            "account_type": "wallet",
            "currency_code": "PKR",
            "opening_balance": "1500.00",
        },
    )
    assert created.status_code == 201
    body = created.json()
    assert body["name"] == "NayaPay"
    assert body["account_type"] == "wallet"
    assert body["balance"] == "1500.00"

    listed = client.get("/api/v1/accounts", headers=headers)
    assert listed.status_code == 200
    assert any(item["name"] == "NayaPay" for item in listed.json())
