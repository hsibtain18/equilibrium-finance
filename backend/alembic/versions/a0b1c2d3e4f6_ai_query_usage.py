"""paid AI query usage (time + token counts only, no text)

Revision ID: a0b1c2d3e4f6
Revises: f3a4b5c6d7e8
Create Date: 2026-12-14
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a0b1c2d3e4f6"
down_revision: Union[str, None] = "f3a4b5c6d7e8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "ai_query_usage",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("model", sa.String(length=120), nullable=True),
        sa.Column("prompt_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("completion_tokens", sa.Integer(), server_default="0", nullable=False),
    )
    op.create_index("ix_ai_query_usage_user_id", "ai_query_usage", ["user_id"])
    op.create_index("ix_ai_query_usage_created_at", "ai_query_usage", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_ai_query_usage_created_at", table_name="ai_query_usage")
    op.drop_index("ix_ai_query_usage_user_id", table_name="ai_query_usage")
    op.drop_table("ai_query_usage")
