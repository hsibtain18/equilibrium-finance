"""Export, clear and delete for the signed-in user."""

import io
import json
import zipfile

from tests.helpers import client, create_account, register_and_login


def _setup() -> dict:
    user = register_and_login()
    user["account"] = create_account(user["headers"], name="Wallet")
    res = client.post(
        "/api/v1/transactions/expenses",
        headers=user["headers"],
        json={
            "account_id": user["account"]["id"],
            "amount": "120.00",
            "occurred_on": "2026-03-01",
            "merchant": "=cmd()",
        },
    )
    assert res.status_code == 201, res.text
    return user


def _export(headers: dict) -> zipfile.ZipFile:
    res = client.get("/api/v1/me/export", headers=headers)
    assert res.status_code == 200, res.text
    assert res.headers["content-type"] == "application/zip"
    return zipfile.ZipFile(io.BytesIO(res.content))


def _login(user: dict) -> int:
    return client.post("/api/v1/auth/login", json={"email": user["email"], "password": user["password"]}).status_code


def test_export_holds_own_data_and_no_secrets():
    user = _setup()
    other = _setup()
    archive = _export(user["headers"])

    data = json.loads(archive.read("data.json"))
    assert data["profile"][0]["email"] == user["email"]
    assert [t["account"] for t in data["transactions"]] == ["Wallet"]
    text = archive.read("data.json").decode()
    assert "password_hash" not in text and "token" not in text
    assert other["email"] not in text
    # Spreadsheet formulas typed into a field are exported as plain text.
    assert "'=cmd()" in archive.read("transactions.csv").decode("utf-8-sig")


def test_clear_data_needs_the_password_and_keeps_the_login():
    user = _setup()
    url = "/api/v1/me/clear-data"

    assert client.post(url, headers=user["headers"], json={}).status_code == 403
    assert client.post(url, headers=user["headers"], json={"password": "wrong-password"}).status_code == 403
    assert len(client.get("/api/v1/accounts", headers=user["headers"]).json()) == 1

    assert client.post(url, headers=user["headers"], json={"password": user["password"]}).status_code == 204
    assert client.get("/api/v1/accounts", headers=user["headers"]).json() == []
    assert client.get("/api/v1/transactions", headers=user["headers"]).json() == []
    assert _login(user) == 200


def test_delete_account_removes_the_login_and_leaves_others_alone():
    user = _setup()
    other = _setup()
    url = "/api/v1/me/delete"

    assert client.post(url, headers=user["headers"], json={"password": "wrong-password"}).status_code == 403
    assert client.post(url, headers=user["headers"], json={"password": user["password"]}).status_code == 204

    assert _login(user) == 401
    assert client.post("/api/v1/accounts", headers=user["headers"], json={"name": "x"}).status_code == 401
    assert len(client.get("/api/v1/transactions", headers=other["headers"]).json()) == 1


def test_needs_sign_in():
    assert client.get("/api/v1/me/export").status_code in (401, 403)
    assert client.post("/api/v1/me/delete", json={"password": "x"}).status_code in (401, 403)


def test_a_friend_keeps_their_trip_when_a_member_deletes_their_account():
    owner = _setup()
    friend = _setup()
    person = client.post(
        "/api/v1/people", headers=owner["headers"], json={"display_name": "Sam", "email": friend["email"]}
    )
    assert person.status_code == 201, person.text
    group = client.post(
        "/api/v1/groups",
        headers=owner["headers"],
        json={"name": "Trip", "group_type": "trip", "member_person_ids": [person.json()["id"]]},
    )
    assert group.status_code == 201, group.text

    res = client.post("/api/v1/me/delete", headers=friend["headers"], json={"password": friend["password"]})
    assert res.status_code == 204, res.text

    detail = client.get(f"/api/v1/groups/{group.json()['id']}", headers=owner["headers"]).json()
    assert [m["display_name"] for m in detail["members"] if m["person_id"]] == ["Sam"]
