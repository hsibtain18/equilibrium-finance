"""Admin data reset API."""

from datetime import date
from uuid import uuid4

import pytest

from app.core.config import get_settings
from tests.helpers import client, create_account, register_and_login

ADMIN = {"X-Admin-Key": "test-admin-key"}


@pytest.fixture(autouse=True)
def _admin_key(monkeypatch):
    monkeypatch.setenv("ADMIN_API_KEY", "test-admin-key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _shared_expense(headers: dict, person_id: str, account_id: str) -> None:
    res = client.post(
        "/api/v1/transactions/expenses/rich",
        headers=headers,
        json={
            "account_id": account_id,
            "amount": "1000.00",
            "occurred_on": date.today().isoformat(),
            "split_mode": "equal",
            "splits": [{"person_id": None}, {"person_id": person_id}],
        },
    )
    assert res.status_code == 201, res.text


def test_routes_need_the_admin_key() -> None:
    assert client.get("/api/v1/admin/data/summary").status_code == 401
    assert client.get("/api/v1/admin/data/summary", headers={"X-Admin-Key": "nope"}).status_code == 401
    assert (
        client.post("/api/v1/admin/data/reset-user", json={"email": "a@example.com"}).status_code == 401
    )
    assert (
        client.post("/api/v1/admin/data/purge-test-accounts", json={"prefix": "qa", "dry_run": False}).status_code
        == 401
    )
    assert client.get("/api/v1/admin/data/summary", headers=ADMIN).status_code == 200


def test_reset_user_wipes_data_but_keeps_the_login() -> None:
    auth = register_and_login()
    headers = auth["headers"]
    account = create_account(headers)
    friend = client.post("/api/v1/people", headers=headers, json={"display_name": "Reset Pal"}).json()
    _shared_expense(headers, friend["id"], account["id"])
    assert client.get("/api/v1/ious", headers=headers).json()

    res = client.post("/api/v1/admin/data/reset-user", headers=ADMIN, json={"email": auth["email"]})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["account_deleted"] is False
    assert body["removed"]["transactions"] == 1
    assert body["removed"]["ious"] == 1

    assert client.get("/api/v1/ious", headers=headers).json() == []
    assert client.get("/api/v1/people", headers=headers).json() == []
    assert client.get("/api/v1/accounts", headers=headers).json() == []
    login = client.post(
        "/api/v1/auth/login", json={"email": auth["email"], "password": auth["password"]}
    )
    assert login.status_code == 200


def test_reset_user_can_reload_the_sample_pack() -> None:
    auth = register_and_login(country_code="PK")
    res = client.post(
        "/api/v1/admin/data/reset-user",
        headers=ADMIN,
        json={"email": auth["email"], "reload_sample": True},
    )
    assert res.status_code == 200, res.text
    assert res.json()["sample_reloaded"] is True
    status = client.get("/api/v1/onboarding/status", headers=auth["headers"]).json()
    assert status["sample_data_active"] is True
    assert status["has_transactions"] is True


def test_reset_user_can_delete_the_account() -> None:
    auth = register_and_login()
    res = client.post(
        "/api/v1/admin/data/reset-user",
        headers=ADMIN,
        json={"email": auth["email"], "delete_account": True},
    )
    assert res.status_code == 200, res.text
    assert res.json()["account_deleted"] is True
    login = client.post(
        "/api/v1/auth/login", json={"email": auth["email"], "password": auth["password"]}
    )
    assert login.status_code == 401


def test_reset_unknown_user_is_404_and_both_options_are_refused() -> None:
    res = client.post(
        "/api/v1/admin/data/reset-user", headers=ADMIN, json={"email": f"nobody-{uuid4().hex[:6]}@example.com"}
    )
    assert res.status_code == 404
    res = client.post(
        "/api/v1/admin/data/reset-user",
        headers=ADMIN,
        json={"email": "x@example.com", "delete_account": True, "reload_sample": True},
    )
    assert res.status_code == 422


def test_resetting_a_friend_unlinks_them_from_the_other_side() -> None:
    a, b = register_and_login(), register_and_login()
    client.post("/api/v1/friends/requests", headers=a["headers"], json={"email": b["email"], "name": "B"})
    incoming = client.get("/api/v1/friends/requests", headers=b["headers"]).json()["incoming"]
    client.post(f"/api/v1/friends/requests/{incoming[0]['id']}/accept", headers=b["headers"])
    person = next(p for p in client.get("/api/v1/people", headers=a["headers"]).json() if p["email"] == b["email"])
    assert person["status"] == "on_app"

    res = client.post(
        "/api/v1/admin/data/reset-user", headers=ADMIN, json={"email": b["email"], "delete_account": True}
    )
    assert res.status_code == 200, res.text
    person = next(p for p in client.get("/api/v1/people", headers=a["headers"]).json() if p["email"] == b["email"])
    assert person["status"] == "name_only"


def test_purge_test_accounts_is_a_dry_run_by_default_and_only_matches_the_prefix() -> None:
    tag = uuid4().hex[:6]
    mine = [register_and_login(email=f"zzqa{i}.{tag}@example.com") for i in range(3)]
    other = register_and_login(email=f"keepme.{tag}@example.com")

    res = client.post("/api/v1/admin/data/purge-test-accounts", headers=ADMIN, json={"prefix": "zzqa"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["dry_run"] is True and body["deleted"] == 0
    assert {m["email"] for m in mine} <= set(body["emails"])
    assert other["email"] not in body["emails"]
    assert client.get("/api/v1/auth/me", headers=mine[0]["headers"]).status_code == 200

    res = client.post(
        "/api/v1/admin/data/purge-test-accounts", headers=ADMIN, json={"prefix": "zzqa", "dry_run": False}
    )
    assert res.status_code == 200, res.text
    assert res.json()["deleted"] >= 3
    for m in mine:
        login = client.post("/api/v1/auth/login", json={"email": m["email"], "password": m["password"]})
        assert login.status_code == 401
    assert client.get("/api/v1/auth/me", headers=other["headers"]).status_code == 200


@pytest.mark.parametrize("prefix", ["q", "", "qa%", "a b", "../", "demo@equilibrium.finance"])
def test_purge_rejects_unsafe_prefixes(prefix: str) -> None:
    res = client.post(
        "/api/v1/admin/data/purge-test-accounts", headers=ADMIN, json={"prefix": prefix, "dry_run": False}
    )
    assert res.status_code == 422


def test_summary_counts_move_with_a_reset() -> None:
    auth = register_and_login()
    account = create_account(auth["headers"])
    person = client.post("/api/v1/people", headers=auth["headers"], json={"display_name": "Count Pal"}).json()
    _shared_expense(auth["headers"], person["id"], account["id"])
    before = client.get("/api/v1/admin/data/summary", headers=ADMIN).json()
    client.post("/api/v1/admin/data/reset-user", headers=ADMIN, json={"email": auth["email"]})
    after = client.get("/api/v1/admin/data/summary", headers=ADMIN).json()
    assert after["transactions"] == before["transactions"] - 1
    assert after["people"] == before["people"] - 1
    assert after["users"] == before["users"]
