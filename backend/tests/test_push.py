"""Phone alerts: a friend request, a group expense and a split."""

from __future__ import annotations

from datetime import date
from uuid import uuid4

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.services import push
from tests.helpers import client, create_account, register_and_login


@pytest.fixture(autouse=True)
def empty_outbox() -> None:
    push.OUTBOX.clear()


def _phone(who: dict, *, lang: str = "en", token: str | None = None) -> str:
    token = token or f"token-{uuid4().hex}"
    res = client.post("/api/v1/push/register", headers=who["headers"], json={"endpoint": token, "lang": lang})
    assert res.status_code == 204, res.text
    return token


def _befriend(a: dict, b: dict) -> str:
    """Returns a's Person id for b."""
    res = client.post("/api/v1/friends/requests", headers=a["headers"], json={"email": b["email"]})
    assert res.status_code == 201, res.text
    request_id = res.json()["request"]["id"]
    assert client.post(f"/api/v1/friends/requests/{request_id}/accept", headers=b["headers"]).status_code == 200
    people = client.get("/api/v1/people", headers=a["headers"]).json()
    return next(p["id"] for p in people if p["linked_user_id"] == b["user_id"])


def _expense(who: dict, account_id: str, **extra) -> None:
    res = client.post(
        "/api/v1/transactions/expenses/rich",
        headers=who["headers"],
        json={
            "account_id": account_id,
            "amount": "900.00",
            "occurred_on": date.today().isoformat(),
            "merchant": "Dinner",
            **extra,
        },
    )
    assert res.status_code == 201, res.text


def _sent_to(token: str) -> list[push.Outgoing]:
    return [m for m in push.OUTBOX if m.token == token]


def test_friend_request_alerts_the_other_person_in_their_language() -> None:
    ali = register_and_login(full_name="Ali")
    sara = register_and_login(full_name="Sara")
    mine = _phone(ali)
    english = _phone(sara)
    urdu = _phone(sara, lang="ur")

    res = client.post("/api/v1/friends/requests", headers=ali["headers"], json={"email": sara["email"]})
    assert res.status_code == 201, res.text

    [first] = _sent_to(english)
    assert first.title == "New friend request"
    assert first.body == "Ali wants to connect with you on USplit."
    assert first.route == "/friends/add?tab=requests"
    assert _sent_to(urdu)[0].title == "دوستی کی نئی درخواست"
    assert _sent_to(mine) == []


def test_split_and_group_expense_alert_the_others_not_the_adder() -> None:
    ali = register_and_login(full_name="Ali")
    sara = register_and_login(full_name="Sara")
    sara_for_ali = _befriend(ali, sara)
    account = create_account(ali["headers"])["id"]
    mine = _phone(ali)
    hers = _phone(sara)

    _expense(ali, account, splits=[{"is_self": True}, {"person_id": sara_for_ali}], split_mode="equal")
    [split] = _sent_to(hers)
    assert split.title == "Ali split an expense with you"
    assert split.body == "Dinner · PKR 900\nYour share: PKR 450"
    assert split.route.startswith("/friends/")

    group = client.post(
        "/api/v1/groups",
        headers=ali["headers"],
        json={"name": "Murree", "group_type": "trip", "member_person_ids": [sara_for_ali]},
    ).json()
    push.OUTBOX.clear()
    _expense(ali, account, group_id=group["id"])
    [added] = _sent_to(hers)
    assert added.title == "Ali added an expense in Murree"
    assert added.body == "Dinner · PKR 900"
    assert _sent_to(mine) == []


def test_own_expense_sends_nothing() -> None:
    ali = register_and_login()
    _phone(ali)
    _expense(ali, create_account(ali["headers"])["id"])
    assert list(push.OUTBOX) == []


def test_phone_moves_to_whoever_signed_in_last_and_stops_after_sign_out() -> None:
    ali = register_and_login(full_name="Ali")
    sara = register_and_login(full_name="Sara")
    token = _phone(sara)
    _phone(ali, token=token)
    client.post("/api/v1/friends/requests", headers=ali["headers"], json={"email": sara["email"]})
    assert _sent_to(token) == []

    zed = register_and_login(full_name="Zed")
    res = client.post("/api/v1/push/unregister", headers=ali["headers"], json={"endpoint": token})
    assert res.status_code == 204
    client.post("/api/v1/friends/requests", headers=zed["headers"], json={"email": ali["email"]})
    assert _sent_to(token) == []


def _key_json() -> str:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    import json

    return json.dumps(
        {
            "type": "service_account",
            "project_id": "usplit-test",
            "client_email": "push@usplit-test.iam.gserviceaccount.com",
            "private_key": pem,
            "token_uri": "https://oauth2.googleapis.com/token",
        }
    )


def test_delivery_posts_to_firebase_and_forgets_a_removed_app(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(push.settings, "firebase_service_account_json", _key_json())
    monkeypatch.setattr(push, "_access_token", lambda info: "access")
    monkeypatch.setattr(push._POOL, "submit", lambda fn, *args: fn(*args))
    calls: list[dict] = []
    answers = iter(
        [
            httpx.Response(200, json={}),
            httpx.Response(404, json={"error": {"details": [{"errorCode": "UNREGISTERED"}]}}),
        ]
    )

    def fake_post(url: str, **kwargs) -> httpx.Response:
        calls.append({"url": url, **kwargs})
        return next(answers)

    monkeypatch.setattr(push.httpx, "post", fake_post)
    ali = register_and_login(full_name="Ali")
    sara = register_and_login(full_name="Sara")
    token = _phone(sara)
    client.post("/api/v1/friends/requests", headers=ali["headers"], json={"email": sara["email"]})

    assert calls[0]["url"] == "https://fcm.googleapis.com/v1/projects/usplit-test/messages:send"
    message = calls[0]["json"]["message"]
    assert message["token"] == token
    assert message["data"] == {"route": "/friends/add?tab=requests"}

    zed = register_and_login(full_name="Zed")
    client.post("/api/v1/friends/requests", headers=zed["headers"], json={"email": sara["email"]})
    assert len(calls) == 2
    # Gone for good, so nothing is queued for it again.
    push.OUTBOX.clear()
    amy = register_and_login(full_name="Amy")
    client.post("/api/v1/friends/requests", headers=amy["headers"], json={"email": sara["email"]})
    assert _sent_to(token) == []


def test_a_bad_key_turns_alerts_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(push.settings, "firebase_service_account_json", "not a key")
    assert push.push_configured() is False
