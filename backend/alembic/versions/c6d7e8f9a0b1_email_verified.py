"""Remember whether an email address was confirmed, and let codes serve that too.

Existing accounts count as confirmed: they signed up before this was asked.

Revision ID: c6d7e8f9a0b1
Revises: b5c6d7e8f9a0
"""

from alembic import op
import sqlalchemy as sa

revision = "c6d7e8f9a0b1"
down_revision = "b5c6d7e8f9a0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column(
        "password_reset_codes", sa.Column("purpose", sa.String(length=16), nullable=False, server_default="reset")
    )


def downgrade() -> None:
    op.execute("DELETE FROM password_reset_codes WHERE purpose <> 'reset'")
    op.drop_column("password_reset_codes", "purpose")
    op.drop_column("users", "email_verified")
