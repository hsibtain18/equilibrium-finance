"""Friend search, requests, invites, emails, and shared-expense notifications."""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.services import mailer, throttle
from tests.helpers import create_account, register_and_login

client = TestClient(app)


def setup_function() -> None:
    throttle.reset_for_tests()
    mailer.clear_outbox_for_tests()


def _emails_to(address: str) -> list[mailer.Outgoing]:
    return [m for m in mailer.OUTBOX if m.to == address]


def _notes(headers: dict, kind: str) -> list[dict]:
    return [n for n in client.get("/api/v1/notifications", headers=headers).json() if n["kind"] == kind]


# --- pure mailer tests (no DB, no network) ------------------------------------


def test_mailer_without_smtp_reports_not_configured_and_keeps_outbox() -> None:
    with patch.object(settings, "smtp_host", ""):
        status = mailer.send_email(mailer.Outgoing("a@example.com", "Hi", "Body"))
    assert status == mailer.NOT_CONFIGURED
    assert mailer.OUTBOX[-1].to == "a@example.com"


def test_mailer_sends_through_smtp_and_strips_header_injection() -> None:
    smtp = MagicMock()
    smtp.__enter__.return_value = smtp
    with (
        patch.object(settings, "smtp_host", "smtp.test"),
        patch.object(settings, "smtp_user", "me"),
        patch.object(settings, "smtp_password", "pw"),
        patch.object(settings, "smtp_use_ssl", False),
        patch.object(settings, "smtp_starttls", True),
        patch("app.services.mailer.smtplib.SMTP", return_value=smtp) as ctor,
    ):
        status = mailer.send_email(mailer.Outgoing("b@example.com", "Evil\r\nBcc: x@y.z", "Body", "<p>Body</p>"))
    assert status == mailer.SENT
    ctor.assert_called_once()
    smtp.starttls.assert_called_once()
    smtp.login.assert_called_once_with("me", "pw")
    sent = smtp.send_message.call_args.args[0]
    assert "\n" not in sent["Subject"] and sent["To"] == "b@example.com"
    assert sent.is_multipart()


def test_mailer_failure_is_reported_not_raised() -> None:
    with (
        patch.object(settings, "smtp_host", "smtp.test"),
        patch("app.services.mailer.smtplib.SMTP", side_effect=OSError("refused")),
    ):
        assert mailer.send_email(mailer.Outgoing("c@example.com", "Hi", "Body")) == mailer.FAILED


def test_render_email_escapes_user_text() -> None:
    text, html_body = mailer.render_email("Hi <b>", ["<script>alert(1)</script>"], cta_label="Go", cta_url="http://x/?a=1&b=2")
    assert "<script>" not in html_body and "&lt;script&gt;" in html_body
    assert "&amp;b=2" in html_body
    assert "Go: http://x/?a=1&b=2" in text


# --- friend request → accept → shared expenses ----------------------------------


def test_friend_request_accept_and_shared_expense_notifications() -> None:
    a = register_and_login(full_name="Alice Aa")
    b = register_and_login(full_name="Bilal Bb")
    ha, hb = a["headers"], b["headers"]

    # Search is exact-email only and tells the UI what to offer.
    found = client.get("/api/v1/friends/search", params={"email": b["email"].upper()}, headers=ha).json()
    assert found["found"] is True and found["name"] == "Bilal Bb" and found["relationship"] == "none"
    missing = client.get("/api/v1/friends/search", params={"email": f"nobody-{uuid4().hex[:6]}@example.com"}, headers=ha).json()
    assert missing["found"] is False and missing["name"] is None
    assert client.get("/api/v1/friends/search", params={"email": a["email"]}, headers=ha).json()["relationship"] == "self"
    assert client.get("/api/v1/friends/search", params={"email": b["email"][:8]}, headers=ha).status_code == 422

    with patch.object(settings, "smtp_host", ""):
        sent = client.post("/api/v1/friends/requests", headers=ha, json={"email": b["email"]})
    assert sent.status_code == 201, sent.text
    body = sent.json()
    assert body["outcome"] == "request_sent" and body["request"]["email_status"] == "not_configured"
    request_id = body["request"]["id"]

    # B is told in-app and by email, with relevant text.
    note = _notes(hb, "friend_request")[0]
    assert "Alice Aa" in note["body"] and a["email"] in note["body"]
    [mail] = _emails_to(b["email"])
    assert "Alice Aa wants to connect" in mail.subject
    assert "/friends/add?tab=requests" in mail.text

    assert client.post("/api/v1/friends/requests", headers=ha, json={"email": b["email"]}).status_code == 409
    assert client.get("/api/v1/friends/search", params={"email": b["email"]}, headers=ha).json()["relationship"] == "request_sent"
    received = client.get("/api/v1/friends/search", params={"email": a["email"]}, headers=hb).json()
    assert received["relationship"] == "request_received" and received["request_id"] == request_id

    incoming = client.get("/api/v1/friends/requests", headers=hb).json()["incoming"]
    assert [r["other_name"] for r in incoming] == ["Alice Aa"] and incoming[0]["other_email"] == a["email"]
    assert client.get("/api/v1/friends/requests", headers=ha).json()["outgoing"][0]["id"] == request_id
    nudges = client.get("/api/v1/ai/nudges", headers=hb).json()
    assert any(n["kind"] == "friend" and n["action_url"].startswith("/friends/add") for n in nudges)

    # Only the addressee can accept.
    assert client.post(f"/api/v1/friends/requests/{request_id}/accept", headers=ha).status_code == 404

    accepted = client.post(f"/api/v1/friends/requests/{request_id}/accept", headers=hb)
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["outcome"] == "accepted"
    assert any(n["title"] == "Friend request accepted" for n in _notes(ha, "friend"))
    assert any("accepted your friend request" in m.subject for m in _emails_to(a["email"]))

    pa = next(p for p in client.get("/api/v1/people", headers=ha).json() if p["email"] == b["email"])
    pb = next(p for p in client.get("/api/v1/people", headers=hb).json() if p["email"] == a["email"])
    assert pa["status"] == "on_app" and pa["linked_user_id"] == b["user_id"]
    assert pb["status"] == "on_app" and pb["linked_user_id"] == a["user_id"]
    assert client.get("/api/v1/friends/search", params={"email": b["email"]}, headers=ha).json()["relationship"] == "friend"
    assert client.post("/api/v1/friends/requests", headers=ha, json={"email": b["email"]}).status_code == 409
    assert client.get("/api/v1/friends/requests", headers=hb).json()["incoming"] == []

    # A adds a group expense split with B: B hears about it, with their share.
    acc_a = create_account(ha, name="Alice Cash")
    acc_b = create_account(hb, name="Bilal Cash")
    group = client.post("/api/v1/groups", headers=ha, json={"name": "Murree", "member_person_ids": [pa["id"]]})
    assert group.status_code == 201, group.text
    group_id = group.json()["id"]
    mailer.clear_outbox_for_tests()
    exp = client.post(
        "/api/v1/transactions/expenses/rich",
        headers=ha,
        json={
            "account_id": acc_a["id"], "amount": "3000.00", "occurred_on": date.today().isoformat(),
            "merchant": "Hotel", "group_id": group_id, "split_mode": "equal",
            "splits": [{"person_id": None}, {"person_id": pa["id"]}],
        },
    )
    assert exp.status_code == 201, exp.text
    shared = _notes(hb, "shared_expense")
    assert len(shared) == 1
    assert "Alice Aa added" in shared[0]["body"] and "Hotel" in shared[0]["body"]
    assert "PKR 3,000" in shared[0]["body"] and "in Murree" in shared[0]["body"] and "Your share: PKR 1,500" in shared[0]["body"]
    assert _notes(ha, "shared_expense") == []  # the person who added it is not told about their own expense
    [mail] = _emails_to(b["email"])
    # The email opens the shared history with whoever added it, not a bare group page.
    assert "/friends/" in mail.text

    # B (a member) adds an expense to the same group: A hears about it.
    exp_b = client.post(
        "/api/v1/transactions/expenses/rich",
        headers=hb,
        json={
            "account_id": acc_b["id"], "amount": "800.00", "occurred_on": date.today().isoformat(),
            "merchant": "Fuel", "group_id": group_id, "split_mode": "equal",
            "splits": [{"person_id": None}, {"person_id": pb["id"]}],
        },
    )
    assert exp_b.status_code == 201, exp_b.text
    told = _notes(ha, "shared_expense")
    assert len(told) == 1 and "Bilal Bb added" in told[0]["body"] and "Your share: PKR 400" in told[0]["body"]
    # The expense lives in B's own ledger: only B's account was debited.
    accounts_a = {x["name"]: x["balance"] for x in client.get("/api/v1/accounts", headers=ha).json()}
    accounts_b = {x["name"]: x["balance"] for x in client.get("/api/v1/accounts", headers=hb).json()}
    assert accounts_a["Alice Cash"] == "7000.00" and accounts_b["Bilal Cash"] == "9200.00"

    # A split with a contact who never accepted is NOT messaged.
    stranger = client.post("/api/v1/people", headers=ha, json={"display_name": "Name Only"}).json()
    before = len(_notes(hb, "shared_expense"))
    client.post(
        "/api/v1/transactions/expenses/rich",
        headers=ha,
        json={
            "account_id": acc_a["id"], "amount": "200.00", "occurred_on": date.today().isoformat(),
            "split_mode": "equal", "splits": [{"person_id": None}, {"person_id": stranger["id"]}],
        },
    )
    assert len(_notes(hb, "shared_expense")) == before


# --- invite an email with no account, cancel, resend, register, decline ------------


def test_invite_unregistered_email_then_register_and_decline() -> None:
    a = register_and_login(full_name="Alice Aa")
    ha = a["headers"]
    newbie = f"newbie-{uuid4().hex[:8]}@example.com"

    assert client.get("/api/v1/friends/search", params={"email": newbie}, headers=ha).json()["found"] is False
    with patch.object(settings, "smtp_host", ""):
        first = client.post("/api/v1/friends/requests", headers=ha, json={"email": newbie, "name": "Newbie"})
    assert first.status_code == 201, first.text
    data = first.json()
    assert data["outcome"] == "invite_sent" and data["request"]["email_status"] == "not_configured"
    assert "no email set up" in data["message"] and f"/auth/register?email=" in data["invite_link"]
    assert data["request"]["other_name"] == "Newbie" and data["request"]["other_on_app"] is False
    [mail] = _emails_to(newbie)
    assert "Alice Aa invited you to Equilibrium Finance" in mail.subject and data["invite_link"] in mail.text
    assert any(n["title"] == "Invitation not emailed" for n in _notes(ha, "invite"))

    # Cancel, then invite again with SMTP "working".
    assert client.delete(f"/api/v1/friends/requests/{data['request']['id']}", headers=ha).status_code == 204
    assert client.get("/api/v1/friends/requests", headers=ha).json()["outgoing"] == []
    smtp = MagicMock()
    smtp.__enter__.return_value = smtp
    with patch.object(settings, "smtp_host", "smtp.test"), patch("app.services.mailer.smtplib.SMTP", return_value=smtp):
        second = client.post("/api/v1/friends/requests", headers=ha, json={"email": newbie})
    assert second.json()["request"]["email_status"] == "sent" and "emailed" in second.json()["message"]
    smtp.send_message.assert_called_once()
    invites = client.get("/api/v1/invites", headers=ha).json()
    assert [i["status"] for i in invites if i["target"] == newbie] == ["sent", "not_configured"]

    # When the invited person signs up with that email, the request is waiting for them.
    c = register_and_login(email=newbie, full_name="Newbie Nn")
    hc = c["headers"]
    assert any("Alice Aa" in n["body"] for n in _notes(hc, "friend_request"))
    incoming = client.get("/api/v1/friends/requests", headers=hc).json()["incoming"]
    assert len(incoming) == 1 and incoming[0]["other_name"] == "Alice Aa"

    declined = client.post(f"/api/v1/friends/requests/{incoming[0]['id']}/decline", headers=hc)
    assert declined.status_code == 200 and declined.json()["status"] == "declined"
    assert client.get("/api/v1/friends/requests", headers=hc).json()["incoming"] == []
    assert client.post("/api/v1/friends/requests", headers=ha, json={"email": newbie}).status_code == 409
    assert client.post("/api/v1/friends/requests", headers=ha, json={"email": a["email"]}).status_code == 400
