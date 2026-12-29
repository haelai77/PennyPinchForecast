"""goals: a plan for each year, and a row for each thing ticked off

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-29 00:20:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0009"
down_revision: str | Sequence[str] | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "goal_plans",
        sa.Column("year", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("plan", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("year", name=op.f("pk_goal_plans")),
    )
    op.create_table(
        "goal_ticks",
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("period", sa.Date(), nullable=False),
        sa.Column(
            "ticked_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["year"], ["goal_plans.year"], name=op.f("fk_goal_ticks_year_goal_plans")
        ),
        sa.PrimaryKeyConstraint("year", "action", "period", name=op.f("pk_goal_ticks")),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("goal_ticks")
    op.drop_table("goal_plans")
