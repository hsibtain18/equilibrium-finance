"""Balances with friends' cash, editing a split, and what friends can see of it."""

from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path

from sqlalchemy import text

from app.db.session import SessionLocal
from app.models.user import User
from tests.helpers import client, create_account, register_and_login

API = "/api/v1"


def _balance(headers: dict, account_id: str) -> float:
    rows = client.get(f"{API}/accounts", headers=headers).json()
    return float(next(a["balance"] for a in rows if a["id"] == account_id))


def _friends() -> tuple[dict, dict, str, str]:
    """Alice and Bilal, connected. Returns both, plus each one's contact id for the other."""
    a, b = register_and_login(full_name="Alice Aa"), register_and_login(full_name="Bilal Bb")
    with SessionLocal() as db:
        for person in (a, b):
            user = db.query(User).filter(User.email == person["email"]).one()
            user.avatar_url = f"https://img.example/{person['full_name'].split()[0]}"
        db.commit()
    assert client.post(f"{API}/friends/requests", headers=a["headers"], json={"email": b["email"]}).status_code == 201
    pending = client.get(f"{API}/friends/requests", headers=b["headers"]).json()["incoming"][0]
    assert pending["other_avatar_url"] == "https://img.example/Alice"
    res = client.post(f"{API}/friends/requests/{pending['id']}/accept", headers=b["headers"])
    assert res.status_code == 200, res.text
    in_a = client.get(f"{API}/people", headers=a["headers"]).json()[0]
    in_b = client.get(f"{API}/people", headers=b["headers"]).json()[0]
    assert in_a["avatar_url"] == "https://img.example/Bilal"
    return a, b, in_a["id"], in_b["id"]


def _split(headers: dict, account_id: str, person_id: str, amount: str = "80", paid: str | None = "20") -> dict:
    friend = {"person_id": person_id, **({"is_payer": True, "paid_amount": paid} if paid else {})}
    res = client.post(
        f"{API}/transactions/expenses/rich",
        headers=headers,
        json={
            "account_id": account_id,
            "amount": amount,
            "occurred_on": date.today().isoformat(),
            "merchant": "Dinner",
            "split_mode": "equal",
            "splits": [{"person_id": None}, friend],
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


def _iou(headers: dict) -> dict:
    rows = client.get(f"{API}/ious", headers=headers).json()
    assert len(rows) == 1, rows
    return rows[0]


def test_friend_paying_part_of_the_bill_only_charges_you_the_rest() -> None:
    a, _b, bilal, _ = _friends()
    h = a["headers"]
    account = create_account(h, opening="0")["id"]
    _split(h, account, bilal)
    assert _balance(h, account) == -60
    assert float(_iou(h)["remaining_amount"]) == 20

    # The rest arrives later: the balance ends at your own half.
    res = client.post(f"{API}/people/{bilal}/settle", headers=h, json={"amount": "20", "direction": "they_owe"})
    assert res.status_code == 200, res.text
    assert _balance(h, account) == -40
    assert _iou(h)["status"] == "settled"


def test_friends_cannot_pay_more_than_the_bill() -> None:
    a, _b, bilal, _ = _friends()
    account = create_account(a["headers"], opening="0")["id"]
    res = client.post(
        f"{API}/transactions/expenses/rich",
        headers=a["headers"],
        json={
            "account_id": account, "amount": "80", "occurred_on": date.today().isoformat(), "split_mode": "equal",
            "splits": [{"person_id": None}, {"person_id": bilal, "paid_amount": "90"}],
        },
    )
    assert res.status_code == 400
    assert _balance(a["headers"], account) == 0


def test_changing_only_the_amount_resizes_the_split() -> None:
    a, _b, bilal, _ = _friends()
    h = a["headers"]
    account = create_account(h, opening="0")["id"]
    txn = _split(h, account, bilal)
    res = client.patch(f"{API}/transactions/{txn['id']}", headers=h, json={"amount": "100", "note": "", "tags": ""})
    assert res.status_code == 200, res.text
    lines = client.get(f"{API}/transactions/{txn['id']}/splits", headers=h).json()
    assert [float(x["amount"]) for x in lines] == [50, 50]
    assert float(lines[1]["paid"]) == 20
    assert float(_iou(h)["remaining_amount"]) == 30
    assert _balance(h, account) == -80


def test_editing_people_shares_and_account() -> None:
    a, _b, bilal, _ = _friends()
    h = a["headers"]
    cash, bank = create_account(h, opening="0")["id"], create_account(h, name="Bank", account_type="bank", opening="0")["id"]
    txn = _split(h, cash, bilal)
    url = f"{API}/transactions/{txn['id']}"
    body = {
        "account_id": bank,
        "split_mode": "exact",
        "splits": [{"person_id": None, "amount": "50"}, {"person_id": bilal, "amount": "30"}],
    }
    assert client.patch(url, headers=h, json=body).status_code == 200
    assert (_balance(h, cash), _balance(h, bank)) == (0, -80)
    assert float(_iou(h)["remaining_amount"]) == 30
    history = client.get(f"{url}/edits", headers=h).json()
    assert "split updated" in history[0]["change_summary"]

    # Stop splitting: the debt goes too.
    assert client.patch(url, headers=h, json={"splits": []}).status_code == 200
    assert client.get(f"{API}/ious", headers=h).json() == []
    assert client.get(f"{url}/splits", headers=h).json() == []


def test_recorded_payments_survive_an_edit_and_cannot_be_undercut() -> None:
    a, _b, bilal, _ = _friends()
    h = a["headers"]
    account = create_account(h, opening="0")["id"]
    txn = _split(h, account, bilal, paid=None)
    assert client.post(f"{API}/ious/{_iou(h)['id']}/settle", headers=h, json={"amount": "30"}).status_code == 200
    assert _balance(h, account) == -50
    url = f"{API}/transactions/{txn['id']}"

    assert client.patch(url, headers=h, json={"amount": "50"}).status_code == 409
    assert client.patch(url, headers=h, json={"splits": []}).status_code == 409
    assert _balance(h, account) == -50  # refused edits change nothing
    assert float(client.get(url, headers=h).json()["amount"]) == 80

    assert client.patch(url, headers=h, json={"amount": "100"}).status_code == 200
    assert float(_iou(h)["remaining_amount"]) == 20
    assert _balance(h, account) == -70


def test_friend_can_open_the_expense_but_not_change_it() -> None:
    a, b, bilal, alice = _friends()
    account = create_account(a["headers"], opening="0")["id"]
    txn = _split(a["headers"], account, bilal)
    url = f"{API}/transactions/{txn['id']}"

    seen = client.get(url, headers=b["headers"]).json()
    assert (seen["can_edit"], seen["added_by"], seen["account_name"]) == (False, "Alice Aa", None)
    you, owner = client.get(f"{url}/splits", headers=b["headers"]).json()
    assert you["is_you"] and float(you["iou_remaining"]) == 20
    assert owner["is_owner"] and owner["person_id"] == alice
    assert owner["avatar_url"] == "https://img.example/Alice"

    event = client.get(f"{API}/people/{alice}/history", headers=b["headers"]).json()["events"][0]
    assert event["transaction_id"] == txn["id"] and float(event["remaining"]) == 20
    assert client.patch(url, headers=b["headers"], json={"amount": "1"}).status_code == 404

    stranger = register_and_login()["headers"]
    assert client.get(url, headers=stranger).status_code == 404
    assert client.get(f"{url}/splits", headers=stranger).status_code == 404


def test_typing_an_email_does_not_reveal_a_photo() -> None:
    _a, b, _, _ = _friends()
    nosy = register_and_login()["headers"]
    person = client.post(f"{API}/people", headers=nosy, json={"display_name": "B", "email": b["email"]}).json()
    assert person["linked_user_id"] and person["avatar_url"] is None


def test_lists_name_who_an_expense_is_split_with() -> None:
    a, _b, bilal, _ = _friends()
    account = create_account(a["headers"])["id"]
    _split(a["headers"], account, bilal)
    row = client.get(f"{API}/transactions", headers=a["headers"]).json()[0]
    assert row["split_people"][0]["avatar_url"] == "https://img.example/Bilal"


def test_editing_a_transfer_moves_both_accounts() -> None:
    h = register_and_login()["headers"]
    one, two = create_account(h, opening="100")["id"], create_account(h, name="Two", opening="0")["id"]
    txn = client.post(
        f"{API}/transfers",
        headers=h,
        json={"from_account_id": one, "to_account_id": two, "amount": "40", "occurred_on": date.today().isoformat()},
    ).json()
    assert client.patch(f"{API}/transactions/{txn['id']}", headers=h, json={"amount": "25"}).status_code == 200
    assert (_balance(h, one), _balance(h, two)) == (75, 25)


def test_migration_gives_back_what_friends_paid() -> None:
    a, _b, bilal, _ = _friends()
    h = a["headers"]
    account = create_account(h, opening="0")["id"]
    _split(h, account, bilal)
    path = Path(__file__).resolve().parents[1] / "alembic/versions/b5c6d7e8f9a0_copaid_balances.py"
    spec = importlib.util.spec_from_file_location("copaid", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with SessionLocal() as db:
        db.execute(text(module._SHIFT.format(sign="-")))  # as the old code left it
        db.commit()
        assert _balance(h, account) == -80
        db.execute(text(module._SHIFT.format(sign="+")))
        db.commit()
    assert _balance(h, account) == -60
