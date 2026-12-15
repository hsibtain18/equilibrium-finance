"""store the text of each paid AI query

Revision ID: b2c3d4e5f6a8
Revises: b1c2d3e4f5a7
Create Date: 2026-12-15
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b2c3d4e5f6a8"
down_revision: Union[str, None] = "b1c2d3e4f5a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("ai_query_usage", sa.Column("query_text", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("ai_query_usage", "query_text")
