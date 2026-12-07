"""Seed Neon/local DB with demo users. Idempotent.

Usage (from backend/):
  .venv/bin/python scripts/seed.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import func, select

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.user import User

DEMO_USERS = [
    {
        "email": "demo@equilibrium.finance",
        "password": "EquilibriumDemo1!",
        "full_name": "Demo User",
    },
    {
        "email": "sara@equilibrium.finance",
        "password": "EquilibriumDemo1!",
        "full_name": "Sara Khan",
    },
    {
        "email": "ali@equilibrium.finance",
        "password": "EquilibriumDemo1!",
        "full_name": "Ali Raza",
    },
]


def seed() -> None:
    db = SessionLocal()
    created = 0
    skipped = 0
    try:
        for row in DEMO_USERS:
            email = row["email"].lower()
            existing = db.scalar(select(User).where(User.email == email))
            if existing is not None:
                skipped += 1
                continue
            db.add(
                User(
                    email=email,
                    password_hash=hash_password(row["password"]),
                    full_name=row["full_name"],
                )
            )
            created += 1
        db.commit()
        total = db.scalar(select(func.count()).select_from(User)) or 0
    finally:
        db.close()

    print(f"seed complete created={created} skipped={skipped} users_total={total}")
    print("demo login: demo@equilibrium.finance / EquilibriumDemo1!")


if __name__ == "__main__":
    seed()
