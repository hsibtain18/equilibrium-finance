"""Which plan each person is on, and a count of the things limited by the month.

Everyone starts on the free plan. Nothing already saved is touched.

Revision ID: d7e8f9a0b1c2
Revises: c6d7e8f9a0b1
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "d7e8f9a0b1c2"
down_revision = "c6d7e8f9a0b1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("plan", sa.String(length=16), nullable=False, server_default="free"))
    op.create_table(
        "plan_usage",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_plan_usage_user_id", "plan_usage", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_plan_usage_user_id", table_name="plan_usage")
    op.drop_table("plan_usage")
    op.drop_column("users", "plan")
