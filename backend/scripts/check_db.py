"""Verify DATABASE_URL connectivity (Neon or local). Run from backend/: python scripts/check_db.py"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text

from app.db.session import engine


def main() -> None:
    with engine.connect() as conn:
        one = conn.execute(text("SELECT 1")).scalar_one()
        version = conn.execute(text("SHOW server_version")).scalar_one()
    print(f"ok select={one} postgres={version}")


if __name__ == "__main__":
    main()
