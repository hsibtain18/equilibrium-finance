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
