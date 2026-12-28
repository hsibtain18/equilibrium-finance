"""Social provider registry + Google login wiring."""

from __future__ import annotations

from unittest.mock import patch
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

from app.services.oauth_google import GoogleCode
from tests.helpers import client


ADMIN = {"X-Admin-Key": "test-admin-key"}


def _ensure_admin_key(monkeypatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("ADMIN_API_KEY", "test-admin-key")
    get_settings.cache_clear()


def test_public_providers_empty_then_appear(monkeypatch) -> None:
    _ensure_admin_key(monkeypatch)

    before = client.get("/api/v1/auth/social-providers")
    assert before.status_code == 200

    created = client.post(
        "/api/v1/auth/social-providers",
        headers=ADMIN,
        json={
            "provider_key": f"google{uuid4().hex[:4]}",
            "display_name": "Google Test",
            "client_id": "test-client-id-12345678",
            "client_secret": "secret",
            "icon": "google",
            "enabled": True,
            "sort_order": 1,
        },
    )
    assert created.status_code == 201, created.text
    key = created.json()["provider_key"]

    public = client.get("/api/v1/auth/social-providers")
    assert public.status_code == 200
    keys = [p["provider_key"] for p in public.json()]
    assert key in keys
    row = next(p for p in public.json() if p["provider_key"] == key)
    assert "client_secret" not in row
    assert "client_id" not in row

    disabled = client.patch(
        f"/api/v1/auth/social-providers/{key}",
        headers=ADMIN,
        json={"enabled": False},
    )
    assert disabled.status_code == 200
    keys_after = [p["provider_key"] for p in client.get("/api/v1/auth/social-providers").json()]
    assert key not in keys_after


def test_admin_key_required(monkeypatch) -> None:
    _ensure_admin_key(monkeypatch)
    res = client.post(
        "/api/v1/auth/social-providers",
        json={
            "provider_key": "apple",
            "display_name": "Apple",
            "client_id": "apple-client-id-123456",
            "enabled": True,
        },
    )
    assert res.status_code == 401


def test_google_social_login_creates_user(monkeypatch) -> None:
    _ensure_admin_key(monkeypatch)
    key = "google"
    client.post(
        "/api/v1/auth/social-providers",
        headers=ADMIN,
        json={
            "provider_key": key,
            "display_name": "Google",
            "client_id": "gis-client-id-12345678",
            "client_secret": "secret",
            "icon": "google",
            "enabled": True,
            "sort_order": 0,
        },
    )

    email = f"social-{uuid4().hex[:8]}@gmail.com"
    fake_claims = {
        "iss": "https://accounts.google.com",
        "sub": f"google-sub-{uuid4().hex}",
        "email": email,
        "email_verified": True,
        "name": "Social User",
    }

    with patch("app.services.social._verify_google_id_token", return_value=fake_claims):
        res = client.post(
            "/api/v1/auth/social/login",
            json={"provider": "google", "id_token": "fake.jwt.token.value"},
        )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["access_token"]
    assert body["refresh_token"]

    me = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )
    assert me.status_code == 200
    assert me.json()["email"] == email


def test_google_redirect_keeps_secret_on_server_and_exchanges_once(monkeypatch) -> None:
    _ensure_admin_key(monkeypatch)
    client.post(
        "/api/v1/auth/social-providers",
        headers=ADMIN,
        json={
            "provider_key": "google",
            "display_name": "Google",
            "client_id": "gis-client-id-12345678",
            "client_secret": "super-secret-value",
            "icon": "google",
            "enabled": True,
            "sort_order": 0,
        },
    )

    start = client.get("/api/v1/auth/social/google/start?country_code=PK", follow_redirects=False)
    assert start.status_code == 302
    location = start.headers["location"]
    assert location.startswith("https://accounts.google.com/o/oauth2/v2/auth?")
    assert "super-secret-value" not in location
    assert "client_id=gis-client-id-12345678" in location
    query = parse_qs(urlparse(location).query)
    assert query["redirect_uri"] == ["http://testserver/api/v1/auth/social/google/callback"]
    state = query["state"][0]

    email = f"redirect-{uuid4().hex[:8]}@gmail.com"
    fake_claims = {
        "iss": "https://accounts.google.com",
        "sub": f"google-sub-{uuid4().hex}",
        "email": email,
        "email_verified": True,
        "name": "Redirect User",
    }
    with (
        patch(
            "app.api.v1.social.exchange_google_code",
            return_value=GoogleCode("fake.jwt.token.value", "access-token"),
        ),
        patch("app.services.social._verify_google_id_token", return_value=fake_claims),
        patch(
            "app.services.social.google_userinfo",
            return_value={"picture": "https://lh3.googleusercontent.com/a/photo", "name": "Redirect User"},
        ),
    ):
        callback = client.get(
            "/api/v1/auth/social/google/callback",
            params={"code": "google-auth-code", "state": state},
            follow_redirects=False,
        )
    assert callback.status_code == 302, callback.text
    back = callback.headers["location"]
    assert back.startswith("http://localhost:4200/auth/social/callback?code=")
    assert "new=1" in back
    handoff = parse_qs(urlparse(back).query)["code"][0]
    assert "super-secret-value" not in back

    exchanged = client.post("/api/v1/auth/social/exchange", json={"code": handoff})
    assert exchanged.status_code == 200, exchanged.text
    assert exchanged.json()["access_token"]
    me = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {exchanged.json()['access_token']}"},
    )
    assert me.json()["email"] == email
    assert me.json()["full_name"] == "Redirect User"
    assert me.json()["avatar_url"] == "https://lh3.googleusercontent.com/a/photo"
    again = client.post("/api/v1/auth/social/exchange", json={"code": handoff})
    assert again.status_code == 401

    mismatch = client.get(
        "/api/v1/auth/social/google/callback",
        params={"code": "x", "state": "not-the-cookie"},
        follow_redirects=False,
    )
    assert mismatch.status_code == 302
    assert mismatch.headers["location"].endswith("error=oauth_state")


def test_sign_in_started_in_the_app_returns_to_the_app(monkeypatch) -> None:
    _ensure_admin_key(monkeypatch)
    client.post(
        "/api/v1/auth/social-providers",
        headers=ADMIN,
        json={
            "provider_key": "google",
            "display_name": "Google",
            "client_id": "gis-client-id-12345678",
            "client_secret": "super-secret-value",
            "icon": "google",
            "enabled": True,
            "sort_order": 0,
        },
    )

    client.get("/api/v1/auth/social/google/start?client=app", follow_redirects=False)
    back = client.get("/api/v1/auth/social/google/callback?error=access_denied", follow_redirects=False)
    assert back.headers["location"] == "com.equilibrium.finance://auth/login?error=oauth_denied"

    client.get("/api/v1/auth/social/google/start", follow_redirects=False)
    web = client.get("/api/v1/auth/social/google/callback?error=access_denied", follow_redirects=False)
    assert web.headers["location"] == "http://localhost:4200/auth/login?error=oauth_denied"
