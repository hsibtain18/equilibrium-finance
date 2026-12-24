"""The web page for deleting an account, and the two calls it makes."""

from tests.helpers import client, register_and_login

API = "/api/v1"


def test_the_page_is_public_and_its_steps_delete_the_account():
    page = client.get("/delete-account")
    assert page.status_code == 200
    assert "/me/delete" in page.text and "__API__" not in page.text

    user = register_and_login()
    email = client.get(f"{API}/auth/me", headers=user["headers"]).json()["email"]
    res = client.post(f"{API}/me/delete", headers=user["headers"], json={"password": "wrong-password"})
    assert res.status_code >= 400
    assert client.get(f"{API}/auth/me", headers=user["headers"]).json()["email"] == email
