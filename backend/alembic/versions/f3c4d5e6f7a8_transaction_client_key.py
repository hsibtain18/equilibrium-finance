"""Remember which app request created a transaction, so a resend does not save it twice.

Revision ID: f3c4d5e6f7a8
Revises: e2b3c4d5e6f7
"""

from alembic import op
import sqlalchemy as sa

revision = "f3c4d5e6f7a8"
down_revision = "e2b3c4d5e6f7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("transactions", sa.Column("client_key", sa.String(length=64), nullable=True))
    op.create_index(
        "uq_transactions_user_client_key", "transactions", ["user_id", "client_key"], unique=True
    )


def downgrade() -> None:
    op.drop_index("uq_transactions_user_client_key", table_name="transactions")
    op.drop_column("transactions", "client_key")
