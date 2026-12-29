"""Give back what friends paid toward a bill: accounts were charged the whole amount.

Revision ID: b5c6d7e8f9a0
Revises: a4b5c6d7e8f9
"""

from alembic import op

revision = "b5c6d7e8f9a0"
down_revision = "a4b5c6d7e8f9"
branch_labels = None
depends_on = None

_SHIFT = """
UPDATE accounts SET balance = accounts.balance {sign} paid.total
FROM (
    SELECT t.account_id, SUM(COALESCE(s.paid_amount, s.amount)) AS total
    FROM transaction_splits s
    JOIN transactions t ON t.id = s.transaction_id
    WHERE s.is_payer AND NOT t.is_sample AND t.txn_type = 'expense'
    GROUP BY t.account_id
) AS paid
WHERE accounts.id = paid.account_id
"""


def upgrade() -> None:
    op.execute(_SHIFT.format(sign="+"))


def downgrade() -> None:
    op.execute(_SHIFT.format(sign="-"))
