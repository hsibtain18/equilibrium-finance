"""Receipt upload and transaction get-by-id."""

from datetime import date

from tests.helpers import client, create_account, register_and_login


def _expense(headers: dict, account_id: str) -> dict:
    res = client.post(
        "/api/v1/transactions/expenses",
        headers=headers,
        json={
            "account_id": account_id,
            "amount": "150.00",
            "occurred_on": date.today().isoformat(),
            "note": "Receipt meal",
            "merchant": "Cafe",
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


def test_get_transaction_by_id() -> None:
    auth = register_and_login()
    account = create_account(auth["headers"])
    txn = _expense(auth["headers"], account["id"])

    res = client.get(f"/api/v1/transactions/{txn['id']}", headers=auth["headers"])
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["id"] == txn["id"]
    assert body["amount"] == "150.00"
    assert body["merchant"] == "Cafe"


def test_upload_and_fetch_receipt() -> None:
    auth = register_and_login()
    account = create_account(auth["headers"])
    txn = _expense(auth["headers"], account["id"])

    upload = client.post(
        f"/api/v1/transactions/{txn['id']}/receipt",
        headers=auth["headers"],
        files={"file": ("bill.jpg", b"\xff\xd8fakejpeg", "image/jpeg")},
    )
    assert upload.status_code == 200, upload.text
    updated = upload.json()
    assert updated["receipt_url"]
    assert updated["receipt_url"].startswith("/api/v1/receipts/")

    filename = updated["receipt_url"].rsplit("/", 1)[-1]
    # Only with a sign-in, and only for someone entitled to the expense.
    url = f"/api/v1/receipts/{filename}"
    assert client.get(url).status_code == 401
    assert client.get(url, headers=register_and_login()["headers"]).status_code == 404

    fetch = client.get(url, headers=auth["headers"])
    assert fetch.status_code == 200
    assert fetch.content == b"\xff\xd8fakejpeg"


def test_receipt_rejects_oversized() -> None:
    auth = register_and_login()
    account = create_account(auth["headers"])
    txn = _expense(auth["headers"], account["id"])

    big = b"x" * (5_000_001)
    res = client.post(
        f"/api/v1/transactions/{txn['id']}/receipt",
        headers=auth["headers"],
        files={"file": ("huge.bin", big, "application/octet-stream")},
    )
    assert res.status_code == 400
