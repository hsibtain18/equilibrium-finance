from datetime import date, timedelta
from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _setup() -> dict[str, str]:
    email = f"rec-{uuid4().hex[:8]}@example.com"
    password = "CorrectHorseBattery!"
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": "Rec User"},
    )
    token = client.post("/api/v1/auth/login", json={"email": email, "password": password}).json()[
        "access_token"
    ]
    headers = {"Authorization": f"Bearer {token}"}
    account = client.post(
        "/api/v1/accounts",
        headers=headers,
        json={
            "name": "HBL Current",
            "account_type": "bank",
            "opening_balance": "20000.00",
        },
    ).json()
    return {"headers": headers, "account_id": account["id"]}


def test_create_list_and_run_due_monthly() -> None:
    ctx = _setup()
    headers = ctx["headers"]
    start = date.today() - timedelta(days=5)

    created = client.post(
        "/api/v1/recurring",
        headers=headers,
        json={
            "account_id": ctx["account_id"],
            "txn_type": "expense",
            "amount": "1500.00",
            "merchant": "Nayatel",
            "note": "Internet",
            "frequency": "monthly",
            "interval": 1,
            "start_on": start.isoformat(),
        },
    )
    assert created.status_code == 201, created.text
    rule = created.json()
    assert rule["merchant"] == "Nayatel"
    assert rule["next_run_on"] == start.isoformat()
    assert rule["is_active"] is True

    listed = client.get("/api/v1/recurring", headers=headers)
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    ran = client.post("/api/v1/recurring/run-due", headers=headers)
    assert ran.status_code == 200, ran.text
    body = ran.json()
    assert body["created"] == 1
    assert body["rules_processed"] == 1

    accounts = client.get("/api/v1/accounts", headers=headers).json()
    bank = next(item for item in accounts if item["id"] == ctx["account_id"])
    assert bank["balance"] == "18500.00"

    rules = client.get("/api/v1/recurring", headers=headers).json()
    assert rules[0]["next_run_on"] > start.isoformat()

    # Second run same day should create nothing
    again = client.post("/api/v1/recurring/run-due", headers=headers).json()
    assert again["created"] == 0


def test_pause_and_delete_recurring() -> None:
    ctx = _setup()
    headers = ctx["headers"]
    created = client.post(
        "/api/v1/recurring",
        headers=headers,
        json={
            "account_id": ctx["account_id"],
            "amount": "500.00",
            "frequency": "weekly",
            "start_on": date.today().isoformat(),
        },
    ).json()

    paused = client.patch(
        f"/api/v1/recurring/{created['id']}",
        headers=headers,
        json={"is_active": False},
    )
    assert paused.status_code == 200
    assert paused.json()["is_active"] is False

    ran = client.post("/api/v1/recurring/run-due", headers=headers).json()
    assert ran["created"] == 0

    deleted = client.delete(f"/api/v1/recurring/{created['id']}", headers=headers)
    assert deleted.status_code == 204
    assert client.get("/api/v1/recurring", headers=headers).json() == []
