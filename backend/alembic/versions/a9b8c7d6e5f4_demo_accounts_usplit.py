"""Move the three demo accounts to usplit.app addresses, keeping everything in them.

Revision ID: a9b8c7d6e5f4
Revises: e8f9a0b1c2d3
"""

import sqlalchemy as sa
from alembic import op

from app.core.security import hash_password, verify_password

revision = "a9b8c7d6e5f4"
down_revision = "e8f9a0b1c2d3"
branch_labels = None
depends_on = None

# The one place the previous name has to stay: it is what the rows are called today.
OLD_DOMAIN = "equilibrium.finance"
OLD_PASSWORD = "EquilibriumDemo1!"
NEW_DOMAIN = "usplit.app"
NEW_PASSWORD = "UsplitDemo1!"


def _move(old_email: str, new_email: str) -> None:
    bind = op.get_bind()
    for table, column in (
        ("users", "email"),
        ("people", "email"),
        ("friend_requests", "addressee_email"),
        ("social_accounts", "email"),
    ):
        bind.execute(
            sa.text(f"UPDATE {table} SET {column} = :new WHERE lower({column}) = :old"),
            {"new": new_email, "old": old_email},
        )


def upgrade() -> None:
    bind = op.get_bind()
    find = sa.text("SELECT password_hash FROM users WHERE email = :email")
    for name in ("demo", "sara", "ali"):
        old, new = f"{name}@{OLD_DOMAIN}", f"{name}@{NEW_DOMAIN}"
        row = bind.execute(find, {"email": old}).first()
        if row is None or bind.execute(find, {"email": new}).first() is not None:
            continue
        _move(old, new)
        # A password someone changed by hand is left as it is.
        if row[0] and verify_password(OLD_PASSWORD, row[0]):
            bind.execute(
                sa.text("UPDATE users SET password_hash = :hash WHERE email = :email"),
                {"hash": hash_password(NEW_PASSWORD), "email": new},
            )


def downgrade() -> None:
    for name in ("demo", "sara", "ali"):
        _move(f"{name}@{NEW_DOMAIN}", f"{name}@{OLD_DOMAIN}")
