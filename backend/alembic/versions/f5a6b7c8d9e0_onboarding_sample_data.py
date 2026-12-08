"""onboarding flags and is_sample markers

Revision ID: f5a6b7c8d9e0
Revises: e4f5a6b7c8d9
Create Date: 2026-12-08
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f5a6b7c8d9e0"
down_revision: Union[str, None] = "e4f5a6b7c8d9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "user_settings",
        sa.Column("tutorial_completed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column(
        "user_settings",
        sa.Column("sample_data_active", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column(
        "user_settings",
        sa.Column("sample_country_code", sa.String(length=2), nullable=True),
    )

    for table in (
        "accounts",
        "categories",
        "transactions",
        "people",
        "ious",
        "expense_groups",
        "budgets",
        "savings_goals",
    ):
        op.add_column(
            table,
            sa.Column("is_sample", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        )


def downgrade() -> None:
    for table in (
        "savings_goals",
        "budgets",
        "expense_groups",
        "ious",
        "people",
        "transactions",
        "categories",
        "accounts",
    ):
        op.drop_column(table, "is_sample")
    op.drop_column("user_settings", "sample_country_code")
    op.drop_column("user_settings", "sample_data_active")
    op.drop_column("user_settings", "tutorial_completed")
