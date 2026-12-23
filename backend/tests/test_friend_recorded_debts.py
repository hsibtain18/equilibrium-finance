"""Debts a friend recorded show up for the person who owes them, without double counting."""

from tests.helpers import client, register_and_login

URL = "/api/v1/ious/recorded-by-friends"


def _friends() -> tuple[dict, dict, str, str]:
    a, b = register_and_login(), register_and_login()
    sent = client.post("/api/v1/friends/requests", headers=a["headers"], json={"email": b["email"]})
    assert sent.status_code == 201, sent.text
    request = client.get("/api/v1/friends/requests", headers=b["headers"]).json()["incoming"][0]
    accepted = client.post(f"/api/v1/friends/requests/{request['id']}/accept", headers=b["headers"])
    assert accepted.status_code == 200, accepted.text
    a_contact = client.get("/api/v1/people", headers=a["headers"]).json()[0]["id"]
    b_contact = client.get("/api/v1/people", headers=b["headers"]).json()[0]["id"]
    return a["headers"], b["headers"], a_contact, b_contact


def _iou(headers: dict, person_id: str, direction: str, amount: str) -> str:
    res = client.post(
        "/api/v1/ious", headers=headers, json={"person_id": person_id, "direction": direction, "amount": amount}
    )
    assert res.status_code == 201, res.text
    return res.json()["id"]


def _amounts(headers: dict) -> list[tuple[str, float]]:
    res = client.get(URL, headers=headers)
    assert res.status_code == 200, res.text
    return [(d["person_id"], float(d["amount"])) for d in res.json()]


def test_debtor_sees_what_a_friend_recorded_until_it_is_settled() -> None:
    a, b, a_contact, b_contact = _friends()
    iou = _iou(a, a_contact, "they_owe", "500.00")
    assert _amounts(b) == [(b_contact, 500)]
    assert _amounts(a) == []
    client.post(f"/api/v1/ious/{iou}/settle", headers=a, json={"amount": "200.00"})
    assert _amounts(b) == [(b_contact, 300)]
    client.post(f"/api/v1/ious/{iou}/settle", headers=a, json={"amount": "300.00"})
    assert _amounts(b) == []


def test_a_debt_both_sides_recorded_is_not_counted_twice() -> None:
    a, b, a_contact, b_contact = _friends()
    _iou(a, a_contact, "they_owe", "500.00")
    _iou(b, b_contact, "i_owe", "400.00")
    assert _amounts(b) == [(b_contact, 100)]


def test_strangers_and_unlinked_contacts_see_nothing() -> None:
    owner, other = register_and_login(), register_and_login()
    contact = client.post(
        "/api/v1/people", headers=owner["headers"], json={"display_name": "X", "email": other["email"]}
    ).json()["id"]
    _iou(owner["headers"], contact, "they_owe", "50.00")
    assert _amounts(other["headers"]) == []
