"""Bank statement imports: what was saved from each file, and remembered column layouts.

Revision ID: e8f9a0b1c2d3
Revises: d7e8f9a0b1c2
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "e8f9a0b1c2d3"
down_revision = "d7e8f9a0b1c2"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "statement_imports",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("account_id", UUID, sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("client_key", sa.String(64), nullable=False),
        sa.Column("file_name", sa.String(160), nullable=False),
        sa.Column("date_from", sa.Date(), nullable=False),
        sa.Column("date_to", sa.Date(), nullable=False),
        sa.Column("saved", sa.Integer(), nullable=False),
        sa.Column("money_in", sa.Numeric(14, 2), nullable=False),
        sa.Column("money_out", sa.Numeric(14, 2), nullable=False),
        sa.Column("balance_adjustment", sa.Numeric(14, 2), nullable=False),
        sa.Column("moved_other_accounts", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("user_id", "client_key", name="uq_statement_imports_user_client_key"),
    )
    op.create_index("ix_statement_imports_user_id", "statement_imports", ["user_id"])
    op.create_table(
        "statement_layouts",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("layout", sa.String(40), nullable=False),
        sa.Column("columns", sa.JSON(), nullable=False),
        sa.UniqueConstraint("user_id", "layout", name="uq_statement_layouts_user_layout"),
    )
    op.add_column("transactions", sa.Column("import_id", UUID, nullable=True))
    op.create_foreign_key(
        "fk_transactions_import_id", "transactions", "statement_imports", ["import_id"], ["id"], ondelete="SET NULL"
    )
    op.create_index("ix_transactions_import_id", "transactions", ["import_id"])


def downgrade() -> None:
    op.drop_index("ix_transactions_import_id", table_name="transactions")
    op.drop_constraint("fk_transactions_import_id", "transactions", type_="foreignkey")
    op.drop_column("transactions", "import_id")
    op.drop_table("statement_layouts")
    op.drop_index("ix_statement_imports_user_id", table_name="statement_imports")
    op.drop_table("statement_imports")
