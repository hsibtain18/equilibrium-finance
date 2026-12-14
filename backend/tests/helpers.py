"""Shared API test helpers."""

from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def register_and_login(
    *,
    email: str | None = None,
    password: str = "CorrectHorseBattery!",
    full_name: str = "Test User",
    country_code: str | None = None,
) -> dict:
    mail = email or f"user-{uuid4().hex[:10]}@example.com"
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": mail,
            "password": password,
            "full_name": full_name,
            **({"country_code": country_code} if country_code else {}),
        },
    )
    assert reg.status_code == 201, reg.text
    login = client.post("/api/v1/auth/login", json={"email": mail, "password": password})
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    me = client.get("/api/v1/auth/me", headers=headers).json()
    return {
        "email": mail,
        "password": password,
        "headers": headers,
        "user_id": me["id"],
        "full_name": full_name,
    }


def create_account(headers: dict, *, name: str = "Cash", account_type: str = "cash", opening: str = "10000.00") -> dict:
    res = client.post(
        "/api/v1/accounts",
        headers=headers,
        json={"name": name, "account_type": account_type, "opening_balance": opening},
    )
    assert res.status_code == 201, res.text
    return res.json()


def create_category(headers: dict, *, name: str = "Food", kind: str = "expense") -> dict:
    res = client.post(
        "/api/v1/categories",
        headers=headers,
        json={"name": name, "kind": kind},
    )
    assert res.status_code == 201, res.text
    return res.json()
