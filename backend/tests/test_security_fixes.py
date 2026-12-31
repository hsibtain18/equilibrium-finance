"""Regression tests for security review fixes."""

from datetime import date
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app
from app.services.rate_limit import reset_rate_limits_for_tests
from tests.helpers import create_account, register_and_login

client = TestClient(app)


def test_social_login_does_not_link_password_account(monkeypatch) -> None:
    reset_rate_limits_for_tests()
    from app.core.config import get_settings

    monkeypatch.setenv("ADMIN_API_KEY", "test-admin-key")
    get_settings.cache_clear()

    email = f"squat-{uuid4().hex[:8]}@gmail.com"
    password = "CorrectHorseBattery!"
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": "Squatter"},
    )

    client.post(
        "/api/v1/auth/social-providers",
        headers={"X-Admin-Key": "test-admin-key"},
        json={
            "provider_key": "google",
            "display_name": "Google",
            "client_id": "cid",
            "client_secret": "secret",
            "icon": "google",
            "enabled": True,
            "sort_order": 0,
        },
    )

    fake_claims = {
        "iss": "https://accounts.google.com",
        "sub": f"google-sub-{uuid4().hex}",
        "email": email,
        "email_verified": True,
        "name": "Real Owner",
    }
    with patch("app.services.social._verify_google_id_token", return_value=fake_claims):
        res = client.post(
            "/api/v1/auth/social/login",
            json={"provider": "google", "id_token": "fake.jwt.token.value"},
        )
    assert res.status_code == 409, res.text
    assert "already exists" in res.json()["detail"]


def test_offline_draft_push_blocked_when_sample_active() -> None:
    auth = register_and_login()
    headers = auth["headers"]
    client.post("/api/v1/onboarding/tutorial/complete", headers=headers)
    # Saved before the sample data was loaded, so it is still waiting to be sent.
    waiting = client.post("/api/v1/offline-drafts", headers=headers, json={"payload_json": '{"kind":"other"}'})
    assert waiting.status_code == 201, waiting.text
    populated = client.post(
        "/api/v1/onboarding/sample-data/populate",
        headers=headers,
        json={"country_code": "PK"},
    )
    assert populated.status_code == 200
    account_id = client.get("/api/v1/home/summary", headers=headers).json()["accounts"][0]["id"]

    queued = client.post(
        "/api/v1/offline-drafts",
        headers=headers,
        json={
            "payload_json": (
                '{"kind":"expense","account_id":"%s","amount":"100",'
                '"occurred_on":"%s","note":"bypass"}'
                % (account_id, date.today().isoformat())
            )
        },
    )
    assert queued.status_code == 409, queued.text

    pushed = client.post("/api/v1/offline-drafts/push", headers=headers)
    assert pushed.status_code == 409, pushed.text


def test_background_sync_with_nothing_waiting_is_not_refused_on_sample_data() -> None:
    headers = register_and_login()["headers"]
    client.post(
        "/api/v1/onboarding/sample-data/populate",
        headers=headers,
        json={"country_code": "PK"},
    )

    pushed = client.post("/api/v1/offline-drafts/push", headers=headers)

    assert pushed.status_code == 200, pushed.text
    assert pushed.json() == {"pushed": 0, "total": 0}


def test_populate_refuses_non_empty_ledger() -> None:
    auth = register_and_login()
    headers = auth["headers"]
    create_account(headers, name="Real Cash")
    res = client.post(
        "/api/v1/onboarding/sample-data/populate",
        headers=headers,
        json={"country_code": "PK"},
    )
    assert res.status_code == 409, res.text
    assert "already has data" in res.json()["detail"]


def test_logout_revokes_refresh_token() -> None:
    reset_rate_limits_for_tests()
    email = f"logout-{uuid4().hex[:8]}@example.com"
    password = "CorrectHorseBattery!"
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": "Logout User"},
    )
    tokens = client.post("/api/v1/auth/login", json={"email": email, "password": password}).json()

    out = client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert out.status_code == 204

    refreshed = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert refreshed.status_code == 401


def test_logout_with_refresh_only_revokes_all_user_tokens() -> None:
    """Expired access tokens must still wipe the refresh family via the refresh row."""
    reset_rate_limits_for_tests()
    email = f"logout2-{uuid4().hex[:8]}@example.com"
    password = "CorrectHorseBattery!"
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": "Logout Two"},
    )
    first = client.post("/api/v1/auth/login", json={"email": email, "password": password}).json()
    second = client.post("/api/v1/auth/login", json={"email": email, "password": password}).json()

    out = client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": first["refresh_token"]},
    )
    assert out.status_code == 204

    assert (
        client.post("/api/v1/auth/refresh", json={"refresh_token": first["refresh_token"]}).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/auth/refresh", json={"refresh_token": second["refresh_token"]}
        ).status_code
        == 401
    )


def test_xff_does_not_bypass_email_rate_limit() -> None:
    reset_rate_limits_for_tests()
    email = f"xff-{uuid4().hex[:8]}@example.com"
    password = "CorrectHorseBattery!"
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": "XFF User"},
    )
    for i in range(5):
        bad = client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "wrong"},
            headers={"X-Forwarded-For": f"203.0.113.{i}"},
        )
        assert bad.status_code == 401
    locked = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
        headers={"X-Forwarded-For": "198.51.100.9"},
    )
    assert locked.status_code == 429
