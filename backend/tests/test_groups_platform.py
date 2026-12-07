from datetime import date
import json

from tests.helpers import client, create_account, register_and_login


def test_create_group_with_members() -> None:
    ctx = register_and_login()
    h = ctx["headers"]
    p = client.post(
        "/api/v1/people",
        headers=h,
        json={"display_name": "Trip Buddy"},
    ).json()
    group = client.post(
        "/api/v1/groups",
        headers=h,
        json={"name": "Murree", "group_type": "trip", "member_person_ids": [p["id"]]},
    )
    assert group.status_code == 201
    assert group.json()["member_count"] >= 2
    listed = client.get("/api/v1/groups", headers=h).json()
    assert any(g["id"] == group.json()["id"] for g in listed)


def test_offline_draft_queue_and_push() -> None:
    ctx = register_and_login()
    h = ctx["headers"]
    acc = create_account(h, opening="3000.00")
    payload = {
        "kind": "expense",
        "account_id": acc["id"],
        "amount": "120.00",
        "occurred_on": date.today().isoformat(),
        "note": "Offline tea",
    }
    queued = client.post(
        "/api/v1/offline-drafts",
        headers=h,
        json={"payload_json": json.dumps(payload)},
    )
    assert queued.status_code == 201
    assert queued.json()["status"] == "queued"
    pushed = client.post("/api/v1/offline-drafts/push", headers=h)
    assert pushed.status_code == 200
    assert pushed.json()["pushed"] == 1
    txns = client.get("/api/v1/transactions", headers=h).json()
    assert any(t.get("note") == "Offline tea" for t in txns)


def test_push_register_creates_notification() -> None:
    ctx = register_and_login()
    h = ctx["headers"]
    res = client.post(
        "/api/v1/push/register",
        headers=h,
        json={"endpoint": "https://push.example/device-1", "enabled": True},
    )
    assert res.status_code == 200
    assert res.json()["kind"] == "push"


def test_transaction_search_and_csv() -> None:
    ctx = register_and_login()
    h = ctx["headers"]
    acc = create_account(h)
    client.post(
        "/api/v1/transactions/expenses",
        headers=h,
        json={
            "account_id": acc["id"],
            "amount": "99.00",
            "occurred_on": date.today().isoformat(),
            "note": "unique-search-marker",
            "merchant": "Cafe",
        },
    )
    found = client.get("/api/v1/transactions", headers=h, params={"q": "unique-search-marker"})
    assert found.status_code == 200
    assert len(found.json()) >= 1
    csv = client.get("/api/v1/transactions/export.csv", headers=h)
    assert csv.status_code == 200
    assert "unique-search-marker" in csv.text
