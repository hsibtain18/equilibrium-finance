"""Trip/group detail ledger and settle."""

from datetime import date

from tests.helpers import client, create_account, register_and_login


def test_group_detail_and_settle_creates_ious() -> None:
    auth = register_and_login()
    headers = auth["headers"]
    account = create_account(headers)

    person = client.post(
        "/api/v1/people",
        headers=headers,
        json={"display_name": "Trip Mate", "email": "mate@example.com"},
    ).json()

    group = client.post(
        "/api/v1/groups",
        headers=headers,
        json={
            "name": "Northern Trip",
            "group_type": "trip",
            "member_person_ids": [person["id"]],
        },
    )
    assert group.status_code == 201, group.text
    group_id = group.json()["id"]

    expense = client.post(
        "/api/v1/transactions/expenses/rich",
        headers=headers,
        json={
            "account_id": account["id"],
            "amount": "1000.00",
            "occurred_on": date.today().isoformat(),
            "note": "Hotel",
            "group_id": group_id,
            "split_mode": "equal",
            "splits": [
                {"person_id": None, "shares": 1},
                {"person_id": person["id"], "shares": 1},
            ],
        },
    )
    assert expense.status_code == 201, expense.text

    detail = client.get(f"/api/v1/groups/{group_id}", headers=headers)
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["name"] == "Northern Trip"
    assert len(body["members"]) >= 2
    assert any(e["id"] == expense.json()["id"] for e in body["expenses"])
    assert body["balances"]

    pool = body["pool"]
    assert float(pool["total_spent"]) == 1000
    assert pool["expense_count"] == 1
    assert float(pool["average_per_member"]) == 500
    assert float(pool["you_paid"]) == 1000
    assert float(pool["your_share"]) == 500
    assert pool["members"][0]["display_name"] == "You"
    mate = next(m for m in pool["members"] if m["person_id"] == person["id"])
    assert float(mate["share"]) == 500
    assert float(mate["paid"]) == 0

    settle = client.post(
        f"/api/v1/groups/{group_id}/settle",
        headers=headers,
        json={"note": "Trip settle Northern Trip"},
    )
    assert settle.status_code == 200, settle.text
    assert settle.json()["status"] == "settled"

    ious = client.get("/api/v1/ious", headers=headers).json()
    assert any(
        i["person_id"] == person["id"] and i["direction"] == "they_owe" for i in ious
    )


def test_pool_counts_co_payer_without_account_as_paid() -> None:
    headers = register_and_login()["headers"]
    account = create_account(headers)
    friend = client.post("/api/v1/people", headers=headers, json={"display_name": "Cash Friend"}).json()
    group_id = client.post(
        "/api/v1/groups",
        headers=headers,
        json={"name": "Hunza", "group_type": "trip", "member_person_ids": [friend["id"]]},
    ).json()["id"]

    expense = client.post(
        "/api/v1/transactions/expenses/rich",
        headers=headers,
        json={
            "account_id": account["id"],
            "amount": "1000.00",
            "occurred_on": date.today().isoformat(),
            "group_id": group_id,
            "split_mode": "equal",
            "payer_person_ids": [friend["id"]],
            "splits": [
                {"person_id": None, "shares": 1},
                {"person_id": friend["id"], "shares": 1, "is_payer": True},
            ],
        },
    )
    assert expense.status_code == 201, expense.text

    body = client.get(f"/api/v1/groups/{group_id}", headers=headers).json()
    mate = next(m for m in body["pool"]["members"] if m["person_id"] == friend["id"])
    assert float(mate["share"]) == 500
    assert float(mate["paid"]) == 500
    assert float(body["pool"]["you_paid"]) == 500
    assert not any(b["person_id"] == friend["id"] and float(b["net_amount"]) != 0 for b in body["balances"])


def _trip_with_cash_friend(paid_amount: str | None) -> tuple[dict, str, dict]:
    """Two-person trip: you and Sara split Rs 1,000 exactly 500 each. Sara may hand over cash."""
    headers = register_and_login()["headers"]
    account = create_account(headers)
    sara = client.post("/api/v1/people", headers=headers, json={"display_name": "Sara Cash"}).json()
    group_id = client.post(
        "/api/v1/groups",
        headers=headers,
        json={"name": "Paid Amount Trip", "group_type": "trip", "member_person_ids": [sara["id"]]},
    ).json()["id"]
    sara_line: dict = {"person_id": sara["id"], "amount": "500.00", "is_payer": True}
    if paid_amount is not None:
        sara_line["paid_amount"] = paid_amount
    expense = client.post(
        "/api/v1/transactions/expenses/rich",
        headers=headers,
        json={
            "account_id": account["id"],
            "amount": "1000.00",
            "occurred_on": date.today().isoformat(),
            "group_id": group_id,
            "split_mode": "exact",
            "splits": [{"person_id": None, "amount": "500.00"}, sara_line],
        },
    )
    assert expense.status_code == 201, expense.text
    return headers, group_id, sara


def test_co_payer_overpaying_leaves_iou_owed_back_to_them() -> None:
    headers, group_id, sara = _trip_with_cash_friend("800.00")
    body = client.get(f"/api/v1/groups/{group_id}", headers=headers).json()
    assert float(body["pool"]["you_paid"]) == 200
    mate = next(m for m in body["pool"]["members"] if m["person_id"] == sara["id"])
    assert float(mate["share"]) == 500
    assert float(mate["paid"]) == 800
    balance = next(b for b in body["balances"] if b["person_id"] == sara["id"])
    assert float(balance["net_amount"]) == 300

    ious = client.get("/api/v1/ious", headers=headers).json()
    assert any(
        i["person_id"] == sara["id"] and i["direction"] == "i_owe" and float(i["amount"]) == 300 for i in ious
    )


def test_co_payer_underpaying_leaves_iou_owed_to_you() -> None:
    headers, group_id, sara = _trip_with_cash_friend("200.00")
    body = client.get(f"/api/v1/groups/{group_id}", headers=headers).json()
    assert float(body["pool"]["you_paid"]) == 800
    balance = next(b for b in body["balances"] if b["person_id"] == sara["id"])
    assert float(balance["net_amount"]) == -300

    ious = client.get("/api/v1/ious", headers=headers).json()
    assert any(
        i["person_id"] == sara["id"] and i["direction"] == "they_owe" and float(i["amount"]) == 300 for i in ious
    )


def test_co_payer_paying_exact_share_owes_nothing() -> None:
    headers, group_id, sara = _trip_with_cash_friend(None)
    body = client.get(f"/api/v1/groups/{group_id}", headers=headers).json()
    assert float(body["pool"]["you_paid"]) == 500
    assert not any(b["person_id"] == sara["id"] and float(b["net_amount"]) != 0 for b in body["balances"])
    ious = client.get("/api/v1/ious", headers=headers).json()
    assert not any(i["person_id"] == sara["id"] for i in ious)


def test_settling_a_trip_does_not_double_count_what_is_already_owed() -> None:
    headers = register_and_login()["headers"]
    account = create_account(headers)
    friend = client.post("/api/v1/people", headers=headers, json={"display_name": "Trip Friend"}).json()
    group_id = client.post(
        "/api/v1/groups",
        headers=headers,
        json={"name": "Cabin", "group_type": "trip", "member_person_ids": [friend["id"]]},
    ).json()["id"]
    expense = client.post(
        "/api/v1/transactions/expenses/rich",
        headers=headers,
        json={
            "account_id": account["id"],
            "amount": "2000.00",
            "occurred_on": date.today().isoformat(),
            "group_id": group_id,
            "split_mode": "equal",
            "splits": [{"person_id": None}, {"person_id": friend["id"]}],
        },
    )
    assert expense.status_code == 201, expense.text

    def owed() -> float:
        history = client.get(f"/api/v1/people/{friend['id']}/history", headers=headers).json()
        return float(history["they_owe"])

    assert owed() == 1000
    for _ in range(2):
        settle = client.post(f"/api/v1/groups/{group_id}/settle", headers=headers, json={})
        assert settle.status_code == 200, settle.text
        assert owed() == 1000


def test_cannot_split_an_expense_with_someone_elses_contact() -> None:
    owner = register_and_login()["headers"]
    stranger = register_and_login()["headers"]
    contact = client.post("/api/v1/people", headers=owner, json={"display_name": "Private Pal"}).json()
    account = create_account(stranger)
    response = client.post(
        "/api/v1/transactions/expenses/rich",
        headers=stranger,
        json={
            "account_id": account["id"],
            "amount": "100.00",
            "occurred_on": date.today().isoformat(),
            "split_mode": "equal",
            "splits": [{"person_id": None}, {"person_id": contact["id"]}],
        },
    )
    assert response.status_code == 404, response.text
    balance = client.get("/api/v1/accounts", headers=stranger).json()[0]["balance"]
    assert float(balance) == float(account["balance"])


def test_trip_balances_use_everything_paid_and_add_up_to_zero() -> None:
    headers = register_and_login()["headers"]
    account = create_account(headers)
    friends = [
        client.post("/api/v1/people", headers=headers, json={"display_name": name}).json()["id"]
        for name in ("Bilal", "Hira")
    ]
    group_id = client.post(
        "/api/v1/groups", headers=headers, json={"name": "Three", "group_type": "trip", "member_person_ids": friends}
    ).json()["id"]
    expense = client.post(
        "/api/v1/transactions/expenses/rich",
        headers=headers,
        json={
            "account_id": account["id"],
            "amount": "300.00",
            "occurred_on": date.today().isoformat(),
            "group_id": group_id,
            "split_mode": "equal",
            "splits": [{"person_id": None}, *({"person_id": f} for f in friends)],
        },
    )
    assert expense.status_code == 201, expense.text

    body = client.get(f"/api/v1/groups/{group_id}", headers=headers).json()
    nets = {b["display_name"]: float(b["net_amount"]) for b in body["balances"]}
    assert nets == {"You": 200, "Bilal": -100, "Hira": -100}


def test_friend_with_an_account_is_listed_once_and_sees_their_own_share() -> None:
    owner = register_and_login()
    friend = register_and_login()
    account = create_account(owner["headers"])
    sent = client.post("/api/v1/friends/requests", headers=owner["headers"], json={"email": friend["email"]})
    assert sent.status_code == 201, sent.text
    request = client.get("/api/v1/friends/requests", headers=friend["headers"]).json()["incoming"][0]
    accepted = client.post(f"/api/v1/friends/requests/{request['id']}/accept", headers=friend["headers"])
    assert accepted.status_code == 200, accepted.text
    contact = client.get("/api/v1/people", headers=owner["headers"]).json()[0]["id"]
    group_id = client.post(
        "/api/v1/groups",
        headers=owner["headers"],
        json={"name": "Pair", "group_type": "trip", "member_person_ids": [contact]},
    ).json()["id"]
    expense = client.post(
        "/api/v1/transactions/expenses/rich",
        headers=owner["headers"],
        json={
            "account_id": account["id"],
            "amount": "1000.00",
            "occurred_on": date.today().isoformat(),
            "group_id": group_id,
            "split_mode": "equal",
            "splits": [{"person_id": None}, {"person_id": contact}],
        },
    )
    assert expense.status_code == 201, expense.text

    pool = client.get(f"/api/v1/groups/{group_id}", headers=friend["headers"]).json()["pool"]
    assert len(pool["members"]) == 2
    assert float(pool["your_share"]) == 500
    assert float(pool["average_per_member"]) == 500
