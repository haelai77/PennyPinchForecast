"""Name unique constraints after all their columns.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-22
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# (table, old name, new name)
RENAMES = [
    ("connections", "uq_connections_provider", "uq_connections_provider_bank_id"),
    ("accounts", "uq_accounts_connection_id", "uq_accounts_connection_id_provider_account_id"),
    (
        "transactions",
        "uq_transactions_account_id",
        "uq_transactions_account_id_provider_transaction_id",
    ),
]


def upgrade() -> None:
    for table, old, new in RENAMES:
        op.execute(f"ALTER TABLE {table} RENAME CONSTRAINT {old} TO {new}")


def downgrade() -> None:
    for table, old, new in RENAMES:
        op.execute(f"ALTER TABLE {table} RENAME CONSTRAINT {new} TO {old}")
