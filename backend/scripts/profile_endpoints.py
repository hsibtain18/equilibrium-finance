"""Time the main read endpoints and count SQL queries per request (dev only).

Usage: cd backend && PYTHONPATH=. .venv/bin/python scripts/profile_endpoints.py
Signs in as the seeded demo user.
"""

from __future__ import annotations

import time

from fastapi.testclient import TestClient
from sqlalchemy import event

from app.db.session import engine
from app.main import app

PATHS = [
    "/api/v1/auth/me",
    "/api/v1/home/summary",
    "/api/v1/onboarding/status",
    "/api/v1/accounts",
    "/api/v1/categories",
    "/api/v1/people",
    "/api/v1/groups",
    "/api/v1/budgets",
    "/api/v1/savings",
    "/api/v1/settings",
    "/api/v1/transactions",
    "/api/v1/ious",
    "/api/v1/nudges",
    "/api/v1/recurring",
    "/api/v1/transactions/quick-defaults",
]


def main() -> None:
    client = TestClient(app)
    count = {"q": 0}

    @event.listens_for(engine, "before_cursor_execute")
    def _count(*_args, **_kwargs) -> None:
        count["q"] += 1

    login = client.post(
        "/api/v1/auth/login", json={"email": "demo@equilibrium.finance", "password": "EquilibriumDemo1!"}
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    for path in PATHS:
        count["q"] = 0
        start = time.perf_counter()
        res = client.get(path, headers=headers)
        ms = (time.perf_counter() - start) * 1000
        print(f"{path:40s} {res.status_code} {ms:7.0f} ms  queries={count['q']}")


if __name__ == "__main__":
    main()
