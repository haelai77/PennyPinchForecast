"""GET /accounts lists each account with its bank, newest balance and recent balances."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.models import PortfolioValue
from tests.seed import add_account, add_balance, add_transactions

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


async def test_past_bank_balances_undo_what_was_booked_since(client, session):
    account = await add_account(session, synced_at=T)
    await add_balance(session, account, "100.00", T)
    ago = [T - timedelta(days=n) for n in (0.5, 3, 20, 40)]
    await add_transactions(session, account, *zip(ago, ["-1", "-10", "50", "999"], strict=True))
    await add_transactions(session, account, (ago[0], "-5"), pending=True)  # not in the balance

    [found] = (await client.get("/api/accounts")).json()

    past = {name: value and Decimal(value) for name, value in found["past"].items()}
    assert past == {"day": 101, "week": 111, "month": 61, "year": None}


async def test_past_investment_values_are_the_recorded_ones(client, session):
    account = await add_account(session, synced_at=T, kind="investment")
    await add_balance(session, account, "100.00", T)
    await add_balance(session, account, "90.00", T - timedelta(days=1, hours=5))
    await add_balance(session, account, "80.00", T - timedelta(days=12))  # too old for a week ago
    month_ago = (T - timedelta(days=31)).date()  # the day before is near enough
    session.add(PortfolioValue(account_id=account, day=month_ago, value=Decimal(70), cash=0))
    await session.commit()

    [found] = (await client.get("/api/accounts")).json()

    assert found["past"] == {"day": "90.0000", "week": None, "month": "70.0000", "year": None}


@pytest.mark.parametrize("bank_behind", [0, 8], ids=["synced-together", "bank-synced-earlier"])
@pytest.mark.parametrize("moved_ago", [20, 25, 28], ids=["since", "after-the-record", "before"])
async def test_moving_money_into_investments_leaves_the_total_alone(
    client, session, bank_behind, moved_ago
):
    moved = T - timedelta(hours=moved_ago)
    bank_synced = T - timedelta(hours=bank_behind)
    bank = await add_account(session, name="Bank", synced_at=bank_synced)
    await add_balance(session, bank, "1000", bank_synced)
    await add_transactions(session, bank, (T - timedelta(days=300), "3000"), (moved, "-2000"))
    shares = await add_account(session, name="Invest", synced_at=T, kind="investment")
    recorded = T - timedelta(hours=26)  # the last value recorded before a day ago
    await add_balance(session, shares, "10000" if moved > recorded else "12000", recorded)
    await add_balance(session, shares, "12000", T)
    await add_transactions(session, shares, (moved, "2000"))
    await add_transactions(session, shares, (T - timedelta(hours=24.5), "-500"), category="TRADE")

    accounts = (await client.get("/api/accounts")).json()

    assert sum(Decimal(a["past"]["day"]) for a in accounts) == 13000


async def test_an_account_opened_this_year_held_nothing_a_year_ago(client, session):
    account = await add_account(session, synced_at=T)
    await add_balance(session, account, "100.00", T)
    await add_transactions(session, account, (T - timedelta(days=60), "100"))

    [found] = (await client.get("/api/accounts")).json()

    assert Decimal(found["past"]["year"]) == 0
