"""GET /accounts lists each account with its bank and newest balance."""

from datetime import UTC, datetime

import pytest

from tests.seed import add_account, add_balance

pytestmark = pytest.mark.anyio

T = datetime(2026, 11, 30, 12, tzinfo=UTC)


async def test_each_account_shows_its_newest_balance(client, session):
    current = await add_account(session, name="Current", synced_at=T)
    await add_balance(session, current, "100.00", T.replace(day=1))
    await add_balance(session, current, "250.50", T)  # newest wins
    await add_balance(session, current, "75.00", T.replace(day=15))
    savings = await add_account(session, name="Savings")  # never synced: no balance yet

    response = await client.get("/api/accounts")

    assert response.status_code == 200
    by_id = {a["id"]: a for a in response.json()}
    assert by_id[current]["balance"]["current"] == "250.5000"  # Decimal as an exact string
    assert by_id[current]["bank"] == "first direct"
    assert by_id[current]["last_synced_at"] is not None
    assert by_id[savings]["balance"] is None
