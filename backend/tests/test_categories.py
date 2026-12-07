from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_create_category() -> None:
    email = f"cat-{uuid4().hex[:8]}@example.com"
    password = "CorrectHorseBattery!"
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": "Cat User"},
    )
    token = client.post("/api/v1/auth/login", json={"email": email, "password": password}).json()[
        "access_token"
    ]
    headers = {"Authorization": f"Bearer {token}"}
    created = client.post(
        "/api/v1/categories",
        headers=headers,
        json={"name": "Education", "kind": "expense", "icon": "school"},
    )
    assert created.status_code == 201
    assert created.json()["name"] == "Education"

    listed = client.get("/api/v1/categories?kind=expense", headers=headers)
    assert listed.status_code == 200
    assert any(item["name"] == "Education" for item in listed.json())
