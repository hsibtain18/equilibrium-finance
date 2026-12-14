from tests.helpers import client, register_and_login


def test_goal_edit_withdraw_delete() -> None:
    headers = register_and_login()["headers"]
    res = client.post(
        "/api/v1/savings",
        headers=headers,
        json={"name": "Laptop", "target_amount": "1000", "current_amount": "100"},
    )
    assert res.status_code == 201, res.text
    gid = res.json()["id"]

    res = client.post(f"/api/v1/savings/{gid}/contribute", headers=headers, json={"amount": "200"})
    assert float(res.json()["current_amount"]) == 300

    res = client.post(f"/api/v1/savings/{gid}/withdraw", headers=headers, json={"amount": "50"})
    assert res.status_code == 200, res.text
    assert float(res.json()["current_amount"]) == 250

    res = client.post(f"/api/v1/savings/{gid}/withdraw", headers=headers, json={"amount": "9999"})
    assert res.status_code == 422

    res = client.patch(f"/api/v1/savings/{gid}", headers=headers, json={"name": "MacBook", "target_amount": "500"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["name"] == "MacBook" and body["progress_pct"] == 50.0

    assert client.delete(f"/api/v1/savings/{gid}", headers=headers).status_code == 204
    assert client.get("/api/v1/savings", headers=headers).json() == []
    assert client.delete(f"/api/v1/savings/{gid}", headers=headers).status_code == 404
