"""Friend history, paying one friend across several split expenses, and what the friend sees."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.services import mailer, throttle
from tests.helpers import client, create_account, register_and_login


def setup_function() -> None:
    throttle.reset_for_tests()
    mailer.clear_outbox_for_tests()


def _person(headers: dict, name: str) -> dict:
    res = client.post("/api/v1/people", headers=headers, json={"display_name": name})
    assert res.status_code == 201, res.text
    return res.json()


def _split(headers: dict, account: dict, total: str, friends: list[dict], note: str) -> dict:
    res = client.post(
        "/api/v1/transactions/expenses/rich",
        headers=headers,
        json={
            "account_id": account["id"],
            "amount": total,
            "occurred_on": date.today().isoformat(),
            "note": note,
            "split_mode": "equal",
            "splits": [{"person_id": None}, *[{"person_id": f["id"]} for f in friends]],
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


def _four_bills() -> tuple[dict, dict, dict, dict, dict]:
    """Sara is in three bills, Ali in all four, Hamza in one. Everyone's share is Rs 1,000."""
    headers = register_and_login()["headers"]
    account = create_account(headers, opening="50000.00")
    sara, ali, hamza = (_person(headers, n) for n in ("Sara", "Ali", "Hamza"))
    first = _split(headers, account, "4000.00", [sara, ali, hamza], "Dinner")
    _split(headers, account, "3000.00", [sara, ali], "Groceries")
    _split(headers, account, "3000.00", [sara, ali], "Cake")
    _split(headers, account, "2000.00", [ali], "Uber")
    return headers, sara, ali, hamza, first


def _history(headers: dict, person: dict) -> dict:
    res = client.get(f"/api/v1/people/{person['id']}/history", headers=headers)
    assert res.status_code == 200, res.text
    return res.json()


def test_each_friend_owes_only_for_the_bills_they_were_in() -> None:
    headers, sara, ali, hamza, _ = _four_bills()
    assert (Decimal(_history(headers, sara)["they_owe"]), _history(headers, sara)["open_count"]) == (3000, 3)
    assert (Decimal(_history(headers, ali)["they_owe"]), _history(headers, ali)["open_count"]) == (4000, 4)
    assert (Decimal(_history(headers, hamza)["they_owe"]), _history(headers, hamza)["open_count"]) == (1000, 1)
    sara_events = [e for e in _history(headers, sara)["events"] if e["kind"] == "split"]
    assert sorted(e["title"] for e in sara_events) == ["Cake", "Dinner", "Groceries"]
    assert all(e["transaction_id"] for e in sara_events)


def test_one_payment_clears_the_oldest_bills_first() -> None:
    headers, sara, *_ = _four_bills()
    res = client.post(f"/api/v1/people/{sara['id']}/settle", headers=headers, json={"amount": "2500.00"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert Decimal(body["they_owe"]) == 500 and body["open_count"] == 1

    by_title = {e["title"]: e for e in body["events"] if e["kind"] == "split"}
    assert by_title["Dinner"]["status"] == "settled" and Decimal(by_title["Dinner"]["remaining"]) == 0
    assert by_title["Groceries"]["status"] == "settled"
    assert by_title["Cake"]["status"] == "open" and Decimal(by_title["Cake"]["remaining"]) == 500
    assert sum(Decimal(e["amount"]) for e in body["events"] if e["kind"] == "settlement") == 2500


def test_cannot_pay_more_than_is_open() -> None:
    headers, sara, *_ = _four_bills()
    too_much = client.post(f"/api/v1/people/{sara['id']}/settle", headers=headers, json={"amount": "3000.01"})
    assert too_much.status_code == 400 and "3,000" in too_much.json()["detail"]
    assert Decimal(_history(headers, sara)["they_owe"]) == 3000


def test_paying_in_full_closes_every_bill_with_that_friend() -> None:
    headers, _, ali, *_ = _four_bills()
    body = client.post(f"/api/v1/people/{ali['id']}/settle", headers=headers, json={"amount": "4000.00"}).json()
    assert Decimal(body["they_owe"]) == 0 and body["open_count"] == 0
    again = client.post(f"/api/v1/people/{ali['id']}/settle", headers=headers, json={"amount": "1.00"})
    assert again.status_code == 400


def test_you_can_pay_back_what_you_owe_the_same_way() -> None:
    headers, _, ali, *_ = _four_bills()
    for amount in ("300.00", "200.00"):
        assert client.post(
            "/api/v1/ious", headers=headers, json={"person_id": ali["id"], "direction": "i_owe", "amount": amount}
        ).status_code == 201
    body = client.post(
        f"/api/v1/people/{ali['id']}/settle", headers=headers, json={"amount": "400.00", "direction": "i_owe"}
    ).json()
    assert Decimal(body["i_owe"]) == 100 and Decimal(body["they_owe"]) == 4000
    assert Decimal(body["net"]) == 3900


def test_split_lines_show_who_owes_what_for_one_bill() -> None:
    headers, sara, ali, hamza, first = _four_bills()
    lines = client.get(f"/api/v1/transactions/{first['id']}/splits", headers=headers).json()
    assert [line["name"] for line in lines] == ["You", "Ali", "Hamza", "Sara"]
    friends = {line["name"]: line for line in lines if not line["is_you"]}
    assert all(Decimal(f["owes"]) == 1000 and f["iou_status"] == "open" for f in friends.values())
    client.post(f"/api/v1/people/{sara['id']}/settle", headers=headers, json={"amount": "1000.00"})
    lines = client.get(f"/api/v1/transactions/{first['id']}/splits", headers=headers).json()
    assert next(x for x in lines if x["name"] == "Sara")["iou_status"] == "settled"


def test_history_is_private_to_the_owner() -> None:
    headers, sara, *_ = _four_bills()
    stranger = register_and_login()["headers"]
    assert client.get(f"/api/v1/people/{sara['id']}/history", headers=stranger).status_code == 404
    assert client.post(f"/api/v1/people/{sara['id']}/settle", headers=stranger, json={"amount": "1"}).status_code == 404


def test_a_friend_on_the_app_sees_the_bill_and_the_payment() -> None:
    a = register_and_login(full_name="Alice Aa")
    b = register_and_login(full_name="Bilal Bb")
    ha, hb = a["headers"], b["headers"]
    request = client.post("/api/v1/friends/requests", headers=ha, json={"email": b["email"]}).json()["request"]
    accepted = client.post(f"/api/v1/friends/requests/{request['id']}/accept", headers=hb).json()
    # Accepting hands back the new friend so the app can open their history straight away.
    pb = next(p for p in client.get("/api/v1/people", headers=hb).json() if p["email"] == a["email"])
    assert accepted["person_id"] == pb["id"]
    pa = next(p for p in client.get("/api/v1/people", headers=ha).json() if p["email"] == b["email"])
    # Alice's "accepted" email opens her history with Bilal.
    assert any(f"/friends/{pa['id']}" in m.text for m in mailer.OUTBOX if m.to == a["email"])
    account = create_account(ha, opening="20000.00")
    mailer.clear_outbox_for_tests()
    _split(ha, account, "3000.00", [pa], "Hotel")
    # The "added a shared expense" email links straight to their history with Alice.
    [mail] = [m for m in mailer.OUTBOX if m.to == b["email"]]
    assert f"/friends/{pb['id']}" in mail.text

    seen = client.get(f"/api/v1/people/{pb['id']}/history", headers=hb).json()
    shared = [e for e in seen["events"] if e["kind"] == "shared_by_them"]
    assert len(shared) == 1 and shared[0]["title"] == "Hotel" and Decimal(shared[0]["amount"]) == 1500
    assert Decimal(seen["they_recorded"]) == 1500

    mailer.clear_outbox_for_tests()
    client.post(f"/api/v1/people/{pa['id']}/settle", headers=ha, json={"amount": "1000.00"})
    told = [n for n in client.get("/api/v1/notifications", headers=hb).json() if n["kind"] == "iou"]
    assert any("recorded that you paid PKR 1,000" in n["body"] for n in told)
    assert any(f"/friends/{pb['id']}" in m.text for m in mailer.OUTBOX if m.to == b["email"])
    assert Decimal(client.get(f"/api/v1/people/{pb['id']}/history", headers=hb).json()["they_recorded"]) == 500
