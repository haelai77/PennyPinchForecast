"""The Alembic migrations, each test on its own scratch database so failures stay contained."""

from collections.abc import Iterator

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from conftest import (
    alembic_config,
    create_database,
    database_url_for,
    drop_database,
    new_test_db_name,
)
from sqlalchemy.engine import make_url


@pytest.fixture
def scratch() -> Iterator[tuple[Config, str]]:
    """An empty database of its own, plus an Alembic config pointing at it."""
    name = new_test_db_name()
    create_database(name)
    url = database_url_for(name)
    psycopg_url = make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)
    try:
        yield alembic_config(url), psycopg_url
    finally:
        drop_database(name)


def test_models_match_migrations(scratch):
    config, _ = scratch
    command.upgrade(config, "head")
    command.check(config)  # raises if autogenerate would produce changes


def test_full_downgrade_and_upgrade(scratch):
    config, _ = scratch
    command.upgrade(config, "head")
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    command.check(config)


def test_upgrade_from_0001_with_an_existing_connection_row(scratch):
    """0002 adds a NOT NULL column; it must cope with rows saved before it existed."""
    config, url = scratch
    command.upgrade(config, "0001")
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO connections (provider, access_token, access_token_expires_at) "
            "VALUES ('truelayer', 'x', now())"
        )

    command.upgrade(config, "head")

    with psycopg.connect(url) as conn:
        assert conn.execute("SELECT count(*) FROM connections").fetchone() == (0,)


def test_the_goals_tables_come_and_go_on_their_own(scratch):
    """0009 can be undone with goals and ticks in it, and leaves the bank data alone."""
    config, url = scratch
    command.upgrade(config, "head")
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("INSERT INTO goal_plans (year, plan) VALUES (2027, '{}')")
        conn.execute("INSERT INTO goal_ticks VALUES (2027, 'garden-water', '2027-06-16')")
        conn.execute("INSERT INTO oauth_attempts (state_hash, expires_at) VALUES ('x', now())")

    command.downgrade(config, "0008")
    command.upgrade(config, "head")

    with psycopg.connect(url) as conn:
        assert conn.execute("SELECT count(*) FROM goal_plans").fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM goal_ticks").fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM oauth_attempts").fetchone() == (1,)


def test_unique_constraints_are_named_after_all_their_columns(scratch):
    config, url = scratch
    command.upgrade(config, "head")
    with psycopg.connect(url) as conn:
        names = {
            row[0]
            for row in conn.execute(
                "SELECT conname FROM pg_constraint WHERE contype = 'u' "
                "AND connamespace = 'public'::regnamespace"
            )
        }
    assert names == {
        "uq_connections_provider_bank_id",
        "uq_accounts_connection_id_provider_account_id",
        "uq_transactions_account_id_provider_transaction_id",
        "uq_balance_snapshots_account_id_as_of",
        "uq_portfolio_values_account_id_day",
    }
