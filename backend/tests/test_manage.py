"""Edit and delete for accounts, categories, budgets, groups, people and IOUs."""

from tests.helpers import client, create_account, create_category, register_and_login

API = "/api/v1"


def _post(headers: dict, path: str, body: dict) -> dict:
    res = client.post(f"{API}{path}", headers=headers, json=body)
    assert res.status_code in (200, 201), res.text
    return res.json()


def _get(headers: dict, path: str):
    return client.get(f"{API}{path}", headers=headers).json()


def _user() -> dict:
    return register_and_login()


def _person(headers: dict, name: str = "Sam", email: str | None = None) -> dict:
    return _post(headers, "/people", {"display_name": name, "email": email})


def test_account_can_be_renamed_and_only_an_empty_one_deleted():
    h = _user()["headers"]
    used = create_account(h, name="Wallet")
    spare = create_account(h, name="Spare")
    _post(h, "/transactions/expenses", {"account_id": used["id"], "amount": "50", "occurred_on": "2026-03-01"})

    res = client.patch(f"{API}/accounts/{used['id']}", headers=h, json={"name": "Cash", "balance": "900"})
    assert res.status_code == 200, res.text
    assert (res.json()["name"], float(res.json()["balance"])) == ("Cash", 900)
    assert client.patch(f"{API}/accounts/{used['id']}", headers=h, json={"name": "Spare"}).status_code == 409

    assert client.delete(f"{API}/accounts/{used['id']}", headers=h).status_code == 409
    assert client.delete(f"{API}/accounts/{spare['id']}", headers=h).status_code == 204
    assert [a["name"] for a in _get(h, "/accounts")] == ["Cash"]


def test_deleting_a_category_keeps_the_entries_and_drops_its_budget():
    h = _user()["headers"]
    account = create_account(h)
    category = create_category(h, name="Fuel")
    _post(h, "/transactions/expenses", {
        "account_id": account["id"], "category_id": category["id"], "amount": "10", "occurred_on": "2026-03-01"})
    budget = _post(h, "/budgets", {"category_id": category["id"], "year": 2026, "month": 3, "limit_amount": "100"})

    res = client.patch(f"{API}/budgets/{budget['id']}", headers=h, json={"limit_amount": "250"})
    assert float(res.json()["limit_amount"]) == 250
    res = client.patch(f"{API}/categories/{category['id']}", headers=h, json={"name": "Petrol"})
    assert res.json()["name"] == "Petrol"

    assert client.delete(f"{API}/categories/{category['id']}", headers=h).status_code == 204
    assert [t["category_id"] for t in _get(h, "/transactions")] == [None]
    assert _get(h, "/budgets?year=2026&month=3") == []


def test_someone_else_cannot_change_your_things():
    mine = _user()["headers"]
    other = _user()["headers"]
    account = create_account(mine)
    person = _person(mine)
    assert client.patch(f"{API}/accounts/{account['id']}", headers=other, json={"name": "x"}).status_code == 404
    assert client.delete(f"{API}/accounts/{account['id']}", headers=other).status_code == 404
    assert client.delete(f"{API}/people/{person['id']}", headers=other).status_code == 404


def test_iou_edit_and_delete_then_person_delete():
    h = _user()["headers"]
    person = _person(h)
    iou = _post(h, "/ious", {"person_id": person["id"], "direction": "they_owe", "amount": "100"})
    _post(h, f"/ious/{iou['id']}/settle", {"amount": "40"})

    assert client.delete(f"{API}/people/{person['id']}", headers=h).status_code == 409  # still owes
    assert client.patch(f"{API}/ious/{iou['id']}", headers=h, json={"amount": "30"}).status_code == 409
    res = client.patch(f"{API}/ious/{iou['id']}", headers=h, json={"amount": "150", "note": "Dinner"})
    assert float(res.json()["remaining_amount"]) == 110

    assert client.delete(f"{API}/ious/{iou['id']}", headers=h).status_code == 204
    res = client.patch(f"{API}/people/{person['id']}", headers=h, json={"display_name": "Samir"})
    assert res.json()["display_name"] == "Samir"
    assert client.delete(f"{API}/people/{person['id']}", headers=h).status_code == 204
    assert _get(h, "/people") == []


def test_a_person_in_a_trip_is_hidden_and_the_trip_keeps_their_name():
    h = _user()["headers"]
    person = _person(h)
    group = _post(h, "/groups", {"name": "Hunza", "group_type": "trip", "member_person_ids": [person["id"]]})

    res = client.patch(f"{API}/groups/{group['id']}", headers=h, json={"name": "Skardu"})
    assert res.json()["name"] == "Skardu"
    assert client.delete(f"{API}/people/{person['id']}", headers=h).status_code == 204
    assert _get(h, "/people") == []
    assert "Sam" in [m["display_name"] for m in _get(h, f"/groups/{group['id']}")["members"]]

    assert client.delete(f"{API}/groups/{group['id']}", headers=h).status_code == 204
    assert _get(h, "/groups") == []


def test_members_can_be_added_after_the_trip_is_made():
    owner = register_and_login()["headers"]
    sam = _person(owner, "Sam")
    ali = _person(owner, "Ali")
    group = client.post(
        f"{API}/groups", headers=owner,
        json={"name": "Hunza", "group_type": "trip", "member_person_ids": [sam["id"]]},
    ).json()
    url = f"{API}/groups/{group['id']}/members"

    res = client.post(url, headers=owner, json={"person_ids": [sam["id"], ali["id"]]})

    assert res.status_code == 200, res.text
    assert sorted(m["display_name"] for m in res.json()["members"] if m["role"] == "member") == ["Ali", "Sam"]
    other = register_and_login()["headers"]
    assert client.post(url, headers=other, json={"person_ids": [ali["id"]]}).status_code == 404
