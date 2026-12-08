"""Upsert social providers from equilibrium .env values.

Usage:
  cd backend && .venv/bin/python scripts/seed_social_providers.py

Set GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET in the project .env first
(copy from your Google Cloud console / attendance app manually).
"""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.core.config import settings  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.schemas.social import SocialProviderUpsert  # noqa: E402
from app.services.social import upsert_provider  # noqa: E402
from pydantic_settings import BaseSettings  # noqa: E402
from pydantic import Field  # noqa: E402


class SocialSeedSettings(BaseSettings):
    google_client_id: str = Field(default="", alias="GOOGLE_CLIENT_ID")
    google_client_secret: str = Field(default="", alias="GOOGLE_CLIENT_SECRET")

    model_config = {
        "env_file": (str(BACKEND.parent / ".env"), str(BACKEND / ".env")),
        "extra": "ignore",
    }


def main() -> None:
    seed = SocialSeedSettings()
    if not seed.google_client_id.strip():
        print("GOOGLE_CLIENT_ID missing in .env — nothing to seed")
        print("Add provider later via POST /api/v1/auth/social-providers with X-Admin-Key")
        if not settings.admin_api_key:
            print("Also set ADMIN_API_KEY in .env for the manage API")
        return

    db = SessionLocal()
    try:
        row = upsert_provider(
            db,
            SocialProviderUpsert(
                provider_key="google",
                display_name="Google",
                client_id=seed.google_client_id.strip(),
                client_secret=seed.google_client_secret.strip() or None,
                icon="google",
                enabled=True,
                sort_order=1,
            ),
        )
        print(f"Upserted social provider: {row.provider_key} enabled={row.enabled}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
