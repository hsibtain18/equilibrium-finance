"""Admin configuration API. Crypto and key-name tests need no database; route tests do."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.crypto import PREFIX, CryptoError, decrypt_value, encrypt_value
from app.main import app
from app.services.config_store import looks_secret

client = TestClient(app)
ADMIN = {"X-Admin-Key": "test-admin-key"}


def test_encrypt_round_trip_and_not_plain() -> None:
    stored = encrypt_value("super-secret")
    assert stored.startswith(PREFIX)
    assert "super-secret" not in stored
    assert decrypt_value(stored) == "super-secret"


def test_decrypt_with_other_key_fails(monkeypatch) -> None:
    monkeypatch.setenv("CONFIG_ENCRYPTION_KEY", "key-one")
    get_settings.cache_clear()
    stored = encrypt_value("abc")
    monkeypatch.setenv("CONFIG_ENCRYPTION_KEY", "key-two")
    get_settings.cache_clear()
    with pytest.raises(CryptoError):
        decrypt_value(stored)
    monkeypatch.delenv("CONFIG_ENCRYPTION_KEY")
    get_settings.cache_clear()


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        ("google.client_secret", True),
        ("llm.api_key", True),
        ("smtp.password", True),
        ("google.client_id", False),
        ("llm.model", False),
    ],
)
def test_secret_detection(key: str, expected: bool) -> None:
    assert looks_secret(key) is expected


def test_config_requires_admin_key(monkeypatch) -> None:
    monkeypatch.setenv("ADMIN_API_KEY", "test-admin-key")
    get_settings.cache_clear()
    assert client.get("/api/v1/admin/config").status_code == 401
    assert client.get("/api/v1/admin/config", headers={"X-Admin-Key": "nope"}).status_code == 401


def test_add_update_mask_and_delete(monkeypatch) -> None:
    monkeypatch.setenv("ADMIN_API_KEY", "test-admin-key")
    get_settings.cache_clear()
    key = f"test.{uuid4().hex[:8]}_secret"

    created = client.post("/api/v1/admin/config", headers=ADMIN, json={"key": key, "value": "s3cret"})
    assert created.status_code == 201
    body = created.json()
    assert body["is_secret"] is True
    assert body["value"] == "********"
    assert "s3cret" not in created.text

    assert client.post("/api/v1/admin/config", headers=ADMIN, json={"key": key, "value": "x"}).status_code == 409

    put = client.put(f"/api/v1/admin/config/{key}", headers=ADMIN, json={"value": "newer"})
    assert put.status_code == 200
    assert "newer" not in put.text

    patched = client.patch(f"/api/v1/admin/config/{key}", headers=ADMIN, json={"description": "note"})
    assert patched.json()["description"] == "note"
    assert patched.json()["has_value"] is True

    assert client.delete(f"/api/v1/admin/config/{key}", headers=ADMIN).status_code == 204
    assert client.get(f"/api/v1/admin/config/{key}", headers=ADMIN).status_code == 404


def test_google_keys_from_config_are_used(monkeypatch) -> None:
    monkeypatch.setenv("ADMIN_API_KEY", "test-admin-key")
    get_settings.cache_clear()
    res = client.put(
        "/api/v1/admin/config",
        headers=ADMIN,
        json={
            "items": [
                {"key": "google.client_id", "value": "cfg-id.apps.googleusercontent.com"},
                {"key": "google.client_secret", "value": "cfg-secret"},
            ]
        },
    )
    assert res.status_code == 200

    from app.db.session import SessionLocal
    from app.services.social import google_oauth_credentials

    with SessionLocal() as db:
        client_id, secret = google_oauth_credentials(db)
    assert client_id == "cfg-id.apps.googleusercontent.com"
    assert secret == "cfg-secret"

    client.delete("/api/v1/admin/config/google.client_id", headers=ADMIN)
    client.delete("/api/v1/admin/config/google.client_secret", headers=ADMIN)


def test_google_endpoint_saves_and_reports_runtime_source(monkeypatch) -> None:
    monkeypatch.setenv("ADMIN_API_KEY", "test-admin-key")
    monkeypatch.setenv("API_PUBLIC_URL", "https://api.example.test")
    get_settings.cache_clear()
    saved = client.put(
        "/api/v1/admin/config/google",
        headers=ADMIN,
        json={"client_id": "id-123.apps.googleusercontent.com", "client_secret": "GOCSPX-not-a-real-secret"},
    )
    assert saved.status_code == 200
    body = saved.json()
    assert body["configured"] is True
    assert body["client_id_source"] == "config"
    assert body["client_secret_source"] == "config"
    assert "GOCSPX" not in saved.text

    # The redirect flow reads the saved keys on the next request, with no restart.
    start = client.get("/api/v1/auth/social/google/start", follow_redirects=False)
    assert start.status_code in (302, 307)
    assert "client_id=id-123.apps.googleusercontent.com" in start.headers["location"]

    assert client.delete("/api/v1/admin/config/google", headers=ADMIN).status_code == 204


def test_saving_google_keys_replaces_the_ones_on_an_existing_provider(monkeypatch) -> None:
    monkeypatch.setenv("ADMIN_API_KEY", "test-admin-key")
    get_settings.cache_clear()
    old = client.post(
        "/api/v1/auth/social-providers", headers=ADMIN,
        json={"provider_key": "google", "display_name": "Google",
              "client_id": "old-placeholder-id", "client_secret": "old-placeholder-secret"},
    )
    assert old.status_code == 201, old.text

    res = client.put(
        "/api/v1/admin/config/google", headers=ADMIN,
        json={"client_id": "new-real-client-id", "client_secret": "new-real-secret"},
    )

    assert res.status_code == 200, res.text
    assert res.json()["client_id"] == "new-real-client-id"
    assert res.json()["client_secret_source"] == "config"
    client.delete("/api/v1/admin/config/google", headers=ADMIN)
