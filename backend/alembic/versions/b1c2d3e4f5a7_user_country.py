"""one country (and so one currency) per profile

Revision ID: b1c2d3e4f5a7
Revises: a0b1c2d3e4f6
Create Date: 2026-12-14
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b1c2d3e4f5a7"
down_revision: Union[str, None] = "a0b1c2d3e4f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Every existing profile was a Pakistan/PKR one, so that is the backfill.
    op.add_column("users", sa.Column("country_code", sa.String(length=2), server_default="PK", nullable=False))


def downgrade() -> None:
    op.drop_column("users", "country_code")
