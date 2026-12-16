"""The AI's SQL: what its login can and can't do."""

from datetime import UTC, datetime, timedelta

import pytest
from seed import add_account, add_transactions
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.analysis import MAX_ROWS, QueryError, run_query

pytestmark = pytest.mark.anyio


async def test_it_reads_the_views(session: AsyncSession, analyst_url: str) -> None:
    account = await add_account(session)
    await add_transactions(session, account, (datetime(2026, 1, 2, tzinfo=UTC), "-12.50"))
    result = await run_query(
        analyst_url,
        "SELECT bank, booked_at::date AS day, amount FROM transactions t "
        "JOIN accounts a ON a.id = t.account_id WHERE description LIKE '%tem';",
    )
    assert result.columns == ["bank", "day", "amount"]
    assert result.rows == [["first direct", "2026-01-02", -12.5]]


async def test_trades_and_own_transfers_are_set_apart(
    session: AsyncSession, analyst_url: str
) -> None:
    bank, savings = await add_account(session), await add_account(session, name="Savings")
    day = datetime(2026, 1, 2, tzinfo=UTC)
    await add_transactions(session, bank, (day, "-500"), (day, "-12.50"))
    await add_transactions(session, savings, (day + timedelta(days=1), "500"))
    await add_transactions(session, savings, (day, "-900"), category="TRADE")
    spending = "SELECT sum(amount) FROM transactions WHERE amount < 0 AND NOT between_own_accounts"
    assert (await run_query(analyst_url, spending)).rows == [[-12.5]]
    assert (await run_query(analyst_url, "SELECT amount FROM trades")).rows == [[-900]]


@pytest.mark.parametrize(
    "table", ["connections", "oauth_attempts", "accounts", "transactions", "forecast_cache"]
)
async def test_the_real_tables_are_refused(analyst_url: str, table: str) -> None:
    with pytest.raises(QueryError, match="permission denied"):
        await run_query(analyst_url, f"SELECT * FROM public.{table}")


async def test_the_views_hold_no_tokens_or_bank_ids(analyst_url: str) -> None:
    result = await run_query(
        analyst_url,
        "SELECT column_name FROM information_schema.columns WHERE table_schema = 'analysis'",
    )
    names = {name for (name,) in result.rows}
    assert names and not names & {
        "access_token",
        "refresh_token",
        "raw",
        "provider_account_id",
        "provider_transaction_id",
    }


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM transactions",
        "SELECT 1) AS a; COMMIT; ALTER ROLE CURRENT_USER PASSWORD 'x'; SELECT * FROM (SELECT 1",
        "SELECT pg_sleep(30)",
    ],
    ids=["a write", "a second statement", "a slow query"],
)
async def test_anything_but_one_quick_select_is_refused(analyst_url: str, sql: str) -> None:
    with pytest.raises(QueryError):
        await run_query(analyst_url, sql)


async def test_long_results_are_cut(analyst_url: str) -> None:
    result = await run_query(analyst_url, "SELECT * FROM generate_series(1, 5000)")
    assert len(result.rows) == MAX_ROWS
    assert result.cut
