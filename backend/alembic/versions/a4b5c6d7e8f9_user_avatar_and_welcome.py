"""Store a profile picture and whether the welcome email has been sent.

Revision ID: a4b5c6d7e8f9
Revises: f3c4d5e6f7a8
"""

from alembic import op
import sqlalchemy as sa

revision = "a4b5c6d7e8f9"
down_revision = "f3c4d5e6f7a8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("avatar_url", sa.String(length=2048), nullable=True))
    op.add_column(
        "users",
        sa.Column("welcome_sent", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("users", "welcome_sent")
    op.drop_column("users", "avatar_url")
