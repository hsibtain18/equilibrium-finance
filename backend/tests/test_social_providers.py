"""Social provider registry + Google login wiring."""

from __future__ import annotations

from unittest.mock import patch
from uuid import uuid4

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
    assert row["client_id"] == "test-client-id-12345678"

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
