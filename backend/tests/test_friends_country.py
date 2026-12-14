"""Friends must share a country (so they share the one currency a profile has)."""

from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app
from app.services import mailer, throttle
from tests.helpers import register_and_login

client = TestClient(app)


def setup_function() -> None:
    throttle.reset_for_tests()
    mailer.clear_outbox_for_tests()


def test_cannot_search_or_request_a_friend_in_another_country() -> None:
    pk = register_and_login(full_name="Pk User", country_code="PK")
    ae = register_and_login(full_name="Ae User", country_code="AE")

    found = client.get("/api/v1/friends/search", params={"email": ae["email"]}, headers=pk["headers"]).json()
    assert found["found"] is True and found["relationship"] == "other_country"

    res = client.post("/api/v1/friends/requests", headers=pk["headers"], json={"email": ae["email"]})
    assert res.status_code == 409
    assert "same country" in res.json()["detail"] and "AED" in res.json()["detail"]
    # Nothing was sent to either side.
    assert client.get("/api/v1/friends/requests", headers=ae["headers"]).json()["incoming"] == []
    assert client.get("/api/v1/friends/requests", headers=pk["headers"]).json()["outgoing"] == []


def test_same_country_friends_still_connect() -> None:
    a = register_and_login(full_name="Ae One", country_code="AE")
    b = register_and_login(full_name="Ae Two", country_code="AE")
    found = client.get("/api/v1/friends/search", params={"email": b["email"]}, headers=a["headers"]).json()
    assert found["relationship"] == "none"
    sent = client.post("/api/v1/friends/requests", headers=a["headers"], json={"email": b["email"]})
    assert sent.status_code == 201, sent.text
    incoming = client.get("/api/v1/friends/requests", headers=b["headers"]).json()["incoming"]
    accepted = client.post(f"/api/v1/friends/requests/{incoming[0]['id']}/accept", headers=b["headers"])
    assert accepted.status_code == 200 and accepted.json()["outcome"] == "accepted"


def test_invite_link_carries_the_inviters_country_and_other_country_signup_is_cancelled() -> None:
    inviter = register_and_login(full_name="Us Inviter", country_code="US")
    newbie = f"newbie-{uuid4().hex[:8]}@example.com"
    sent = client.post("/api/v1/friends/requests", headers=inviter["headers"], json={"email": newbie})
    assert sent.status_code == 201, sent.text
    assert "country=US" in sent.json()["invite_link"]

    # The invited person signs up in another country: the request must not connect them.
    joined = register_and_login(email=newbie, full_name="Pk Newbie", country_code="PK")
    assert client.get("/api/v1/friends/requests", headers=joined["headers"]).json()["incoming"] == []
    assert client.get("/api/v1/friends/requests", headers=inviter["headers"]).json()["outgoing"] == []
    notes = client.get("/api/v1/notifications", headers=inviter["headers"]).json()
    assert any(n["title"] == "Invitation can't connect" for n in notes)


def test_country_cannot_change_once_connected_to_a_friend() -> None:
    a = register_and_login(full_name="A One", country_code="PK")
    b = register_and_login(full_name="B Two", country_code="PK")
    client.post("/api/v1/friends/requests", headers=a["headers"], json={"email": b["email"]})
    req = client.get("/api/v1/friends/requests", headers=b["headers"]).json()["incoming"][0]
    assert client.post(f"/api/v1/friends/requests/{req['id']}/accept", headers=b["headers"]).status_code == 200

    res = client.put("/api/v1/auth/me/country", headers=a["headers"], json={"country_code": "US"})
    assert res.status_code == 409 and "friends" in res.json()["detail"]
