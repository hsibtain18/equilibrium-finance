from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app
from app.services.mailer import OUTBOX, clear_outbox_for_tests
from app.services.rate_limit import reset_rate_limits_for_tests

client = TestClient(app)


def test_register_emails_the_account_details() -> None:
    reset_rate_limits_for_tests()
    clear_outbox_for_tests()
    email = f"welcome-{uuid4().hex[:10]}@example.com"
    registered = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "CorrectHorseBattery!", "full_name": "Ayesha", "country_code": "PK"},
    )
    assert registered.status_code == 201, registered.text
    mail = OUTBOX[-1]
    assert mail.to == email
    assert "Ayesha" in mail.text
    assert email in mail.text
    assert "Pakistan" in mail.text and "PKR" in mail.text
    assert "#1F6F5C" in (mail.html or "")


def test_an_email_link_opens_the_app_on_that_screen() -> None:
    opened = client.get("/join/friends/add", follow_redirects=False)
    assert opened.status_code == 302
    assert opened.headers["location"] == "com.equilibrium.finance://friends/add"
    invited = client.get(
        "/join/auth/register",
        params={"email": "friend@example.com", "invite": "tok", "country": "PK"},
        follow_redirects=False,
    )
    assert invited.headers["location"].startswith("com.equilibrium.finance://auth/register?")
    assert "invite=tok" in invited.headers["location"]
    blocked = client.get("/join/https://evil.example", follow_redirects=False)
    assert blocked.headers["location"] == "com.equilibrium.finance://auth/login"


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
