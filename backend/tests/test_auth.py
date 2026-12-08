from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app
from app.services.rate_limit import reset_rate_limits_for_tests

client = TestClient(app)


def test_login_and_me() -> None:
    reset_rate_limits_for_tests()
    email = f"login-{uuid4().hex[:10]}@example.com"
    password = "CorrectHorseBattery!"

    registered = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": "Login User"},
    )
    assert registered.status_code == 201

    login = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200
    tokens = login.json()
    assert "access_token" in tokens
    assert "refresh_token" in tokens

    me = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )
    assert me.status_code == 200
    assert me.json()["email"] == email

    bad = client.post("/api/v1/auth/login", json={"email": email, "password": "not-the-password"})
    assert bad.status_code == 401


def test_refresh_rotates_tokens() -> None:
    reset_rate_limits_for_tests()
    email = f"refresh-{uuid4().hex[:10]}@example.com"
    password = "CorrectHorseBattery!"
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": "Refresh User"},
    )
    tokens = client.post("/api/v1/auth/login", json={"email": email, "password": password}).json()

    refreshed = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert refreshed.status_code == 200, refreshed.text
    body = refreshed.json()
    assert body["access_token"]
    assert body["refresh_token"] != tokens["refresh_token"]

    reuse = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert reuse.status_code == 401


def test_login_rate_limit_locks_out() -> None:
    reset_rate_limits_for_tests()
    email = f"limit-{uuid4().hex[:10]}@example.com"
    password = "CorrectHorseBattery!"
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": "Limit User"},
    )
    for _ in range(5):
        bad = client.post("/api/v1/auth/login", json={"email": email, "password": "wrong-password"})
        assert bad.status_code == 401

    locked = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert locked.status_code == 429
    assert "Too many login attempts" in locked.json()["detail"]
