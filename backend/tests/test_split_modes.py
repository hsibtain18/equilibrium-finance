from datetime import date

from tests.helpers import client, create_account, register_and_login


def _person(headers: dict, name: str) -> dict:
    return client.post("/api/v1/people", headers=headers, json={"display_name": name}).json()


def test_percent_split_mode() -> None:
    ctx = register_and_login()
    h = ctx["headers"]
    acc = create_account(h, opening="5000.00")
    buddy = _person(h, "Percent Buddy")
    res = client.post(
        "/api/v1/transactions/expenses/rich",
        headers=h,
        json={
            "account_id": acc["id"],
            "amount": "1000.00",
            "occurred_on": date.today().isoformat(),
            "split_mode": "percent",
            "splits": [
                {"person_id": None, "percent": "40"},
                {"person_id": buddy["id"], "percent": "60"},
            ],
        },
    )
    assert res.status_code == 201, res.text
    ious = client.get("/api/v1/ious", headers=h).json()
    assert any(i["person_id"] == buddy["id"] and i["amount"] == "600.00" for i in ious)


def test_shares_split_mode() -> None:
    ctx = register_and_login()
    h = ctx["headers"]
    acc = create_account(h, opening="5000.00")
    a = _person(h, "Share A")
    b = _person(h, "Share B")
    res = client.post(
        "/api/v1/transactions/expenses/rich",
        headers=h,
        json={
            "account_id": acc["id"],
            "amount": "900.00",
            "occurred_on": date.today().isoformat(),
            "split_mode": "shares",
            "splits": [
                {"person_id": None, "shares": 1},
                {"person_id": a["id"], "shares": 1},
                {"person_id": b["id"], "shares": 1},
            ],
        },
    )
    assert res.status_code == 201, res.text
    ious = client.get("/api/v1/ious", headers=h).json()
    assert sum(1 for i in ious if i["person_id"] in {a["id"], b["id"]}) == 2


def test_multi_payer_skips_iou_for_co_payer() -> None:
    ctx = register_and_login()
    h = ctx["headers"]
    acc = create_account(h, opening="5000.00")
    co = _person(h, "Co Payer")
    other = _person(h, "Other")
    res = client.post(
        "/api/v1/transactions/expenses/rich",
        headers=h,
        json={
            "account_id": acc["id"],
            "amount": "600.00",
            "occurred_on": date.today().isoformat(),
            "split_mode": "equal",
            "payer_person_ids": [co["id"]],
            "splits": [
                {"person_id": None},
                {"person_id": co["id"], "is_payer": True},
                {"person_id": other["id"]},
            ],
        },
    )
    assert res.status_code == 201, res.text
    ious = client.get("/api/v1/ious", headers=h).json()
    assert not any(i["person_id"] == co["id"] for i in ious)
    assert any(i["person_id"] == other["id"] for i in ious)
