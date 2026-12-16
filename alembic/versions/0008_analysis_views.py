"""analysis views: the only tables the AI's read-only login can see

Adds an `analysis` schema of views without bank tokens, bank account IDs or raw bank records.
scripts/create_analyst.py makes the login that may read them (its password can't live in Git).
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

VIEWS = {
    "accounts": """
        SELECT a.id, c.bank_name AS bank, a.display_name AS name, a.kind, a.account_type, a.currency
        FROM public.accounts a JOIN public.connections c ON c.id = a.connection_id""",
    # Shares bought and sold are kept apart, so a sum of transactions is never off by a trade.
    # between_own_accounts: the same amount went the other way in another account within 4 days.
    "transactions": """
        SELECT t.id, t.account_id, t.booked_at, t.description, t.merchant_name, t.amount,
               t.currency, t.category AS payment_type, t.is_pending,
               EXISTS (
                   SELECT FROM public.transactions o
                   WHERE o.amount = -t.amount AND o.currency = t.currency
                     AND o.account_id <> t.account_id
                     AND o.booked_at BETWEEN t.booked_at - interval '4 days'
                                         AND t.booked_at + interval '4 days'
                     AND o.category IS DISTINCT FROM 'TRADE'
               ) AS between_own_accounts
        FROM public.transactions t
        WHERE t.category IS DISTINCT FROM 'TRADE'""",
    "trades": """
        SELECT id, account_id, booked_at, description, amount, currency
        FROM public.transactions WHERE category = 'TRADE'""",
    "balances": """
        SELECT account_id, as_of, current AS balance, currency
        FROM public.balance_snapshots""",
    "portfolio_values": """
        SELECT account_id, day, value, cash
        FROM public.portfolio_values""",
}


def upgrade() -> None:
    """Create the schema and its views."""
    op.execute("CREATE SCHEMA analysis")
    for name, query in VIEWS.items():
        op.execute(f"CREATE VIEW analysis.{name} AS {query}")


def downgrade() -> None:
    """Drop the schema with its views."""
    op.execute("DROP SCHEMA analysis CASCADE")
