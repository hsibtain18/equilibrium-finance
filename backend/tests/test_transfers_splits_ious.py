from datetime import date

from tests.helpers import client, create_account, create_category, register_and_login


def test_transfer_moves_balances() -> None:
    ctx = register_and_login()
    h = ctx["headers"]
    a = create_account(h, name="Bank A", account_type="bank", opening="5000.00")
    b = create_account(h, name="Cash B", account_type="cash", opening="1000.00")
    res = client.post(
        "/api/v1/transfers",
        headers=h,
        json={
            "from_account_id": a["id"],
            "to_account_id": b["id"],
            "amount": "750.00",
            "occurred_on": date.today().isoformat(),
            "note": "ATM",
        },
    )
    assert res.status_code == 201
    assert res.json()["txn_type"] == "transfer"
    accounts = {x["id"]: x for x in client.get("/api/v1/accounts", headers=h).json()}
    assert accounts[a["id"]]["balance"] == "4250.00"
    assert accounts[b["id"]]["balance"] == "1750.00"


def test_rich_expense_equal_split_creates_iou() -> None:
    ctx = register_and_login()
    h = ctx["headers"]
    acc = create_account(h, name="Wallet", opening="5000.00")
    person = client.post(
        "/api/v1/people",
        headers=h,
        json={"display_name": "Sara", "email": "sara-split@example.com"},
    ).json()
    res = client.post(
        "/api/v1/transactions/expenses/rich",
        headers=h,
        json={
            "account_id": acc["id"],
            "amount": "1000.00",
            "occurred_on": date.today().isoformat(),
            "note": "Dinner",
            "splits": [
                {"person_id": None, "user_id": None, "amount": "500.00", "shares": 1},
                {"person_id": person["id"], "amount": "500.00", "shares": 1},
            ],
        },
    )
    assert res.status_code == 201, res.text
    ious = client.get("/api/v1/ious", headers=h).json()
    assert any(i["person_id"] == person["id"] and i["remaining_amount"] == "500.00" for i in ious)


def test_iou_settle_partial_then_full() -> None:
    ctx = register_and_login()
    h = ctx["headers"]
    person = client.post(
        "/api/v1/people",
        headers=h,
        json={"display_name": "Ali", "invite": True},
    ).json()
    iou = client.post(
        "/api/v1/ious",
        headers=h,
        json={"person_id": person["id"], "direction": "they_owe", "amount": "900.00", "note": "Taxi"},
    ).json()
    partial = client.post(
        f"/api/v1/ious/{iou['id']}/settle",
        headers=h,
        json={"amount": "300.00"},
    )
    assert partial.status_code == 200
    assert partial.json()["remaining_amount"] == "600.00"
    assert partial.json()["status"] == "open"
    done = client.post(
        f"/api/v1/ious/{iou['id']}/settle",
        headers=h,
        json={"amount": "600.00"},
    )
    assert done.status_code == 200
    assert done.json()["status"] == "settled"
    assert done.json()["remaining_amount"] == "0.00"


def test_budget_progress_and_warning_notification() -> None:
    ctx = register_and_login()
    h = ctx["headers"]
    acc = create_account(h, opening="20000.00")
    cat = create_category(h, name="FoodTest")
    today = date.today()
    budget = client.post(
        "/api/v1/budgets",
        headers=h,
        json={
            "category_id": cat["id"],
            "year": today.year,
            "month": today.month,
            "limit_amount": "1000.00",
        },
    )
    assert budget.status_code == 201
    client.post(
        "/api/v1/transactions/expenses/rich",
        headers=h,
        json={
            "account_id": acc["id"],
            "category_id": cat["id"],
            "amount": "850.00",
            "occurred_on": today.isoformat(),
            "note": "Near limit",
        },
    )
    rows = client.get("/api/v1/budgets", headers=h).json()
    food = next(r for r in rows if r["category_id"] == cat["id"])
    assert food["warning"] is True
    assert food["progress_pct"] >= 80
    notes = client.get("/api/v1/notifications", headers=h).json()
    assert any(n["kind"] == "budget" for n in notes)
