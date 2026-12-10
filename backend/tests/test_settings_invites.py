"""User settings, invites, and push subscription persistence."""

from unittest.mock import patch

from app.core.config import settings
from app.services import mailer
from tests.helpers import client, register_and_login


def test_settings_get_and_patch() -> None:
    auth = register_and_login(full_name="Settings User")
    headers = auth["headers"]

    got = client.get("/api/v1/settings", headers=headers)
    assert got.status_code == 200, got.text
    body = got.json()
    assert body["hide_balances"] is False
    assert body["display_name"] == "Settings User"
    assert body["email"] == auth["email"]

    patched = client.patch(
        "/api/v1/settings",
        headers=headers,
        json={
            "hide_balances": True,
            "display_name": "Hassan",
            "phone": "+923001234567",
            "city": "Karachi",
        },
    )
    assert patched.status_code == 200, patched.text
    data = patched.json()
    assert data["hide_balances"] is True
    assert data["display_name"] == "Hassan"
    assert data["phone"] == "+923001234567"
    assert data["city"] == "Karachi"

    me = client.get("/api/v1/auth/me", headers=headers).json()
    assert me["full_name"] == "Hassan"


def test_invite_person_queues_notification() -> None:
    auth = register_and_login()
    headers = auth["headers"]
    person = client.post(
        "/api/v1/people",
        headers=headers,
        json={"display_name": "Amina", "email": "amina@example.com"},
    )
    assert person.status_code == 201, person.text
    person_id = person.json()["id"]

    with patch.object(settings, "smtp_host", ""):
        invite = client.post(f"/api/v1/people/{person_id}/invite", headers=headers)
    assert invite.status_code == 201, invite.text
    body = invite.json()
    assert body["channel"] == "email"
    assert body["target"] == "amina@example.com"
    assert body["status"] == "not_configured"  # no SMTP in tests: recorded honestly, never "sent"
    assert any(m.to == "amina@example.com" and "invited you" in m.subject for m in mailer.OUTBOX)
    assert body["person_name"] == "Amina"
    assert body["token"]

    listed = client.get("/api/v1/invites", headers=headers)
    assert listed.status_code == 200
    assert any(i["id"] == body["id"] for i in listed.json())

    notes = client.get("/api/v1/notifications", headers=headers).json()
    assert any(n["kind"] == "invite" for n in notes)


def test_push_register_persists_subscription() -> None:
    auth = register_and_login()
    headers = auth["headers"]
    endpoint = "https://push.example.com/sub/abc123xyz"

    res = client.post(
        "/api/v1/push/register",
        headers=headers,
        json={"endpoint": endpoint, "enabled": True, "keys_json": '{"p256dh":"x"}'},
    )
    assert res.status_code == 200, res.text
    assert res.json()["kind"] == "push"

    again = client.post(
        "/api/v1/push/register",
        headers=headers,
        json={"endpoint": endpoint, "enabled": False},
    )
    assert again.status_code == 200
