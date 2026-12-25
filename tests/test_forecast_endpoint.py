"""GET /forecast: the baseline on the total across accounts, with the payments behind it."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update

from app.models import Account, Connection, PortfolioValue
from tests.seed import add_account, add_balance, add_transactions

pytestmark = pytest.mark.anyio

AS_OF = datetime(2026, 11, 30, 12, tzinfo=UTC)


def on(month: int, day: int) -> datetime:
    """A time on the given day of 2026."""
    return datetime(2026, month, day, 9, tzinfo=UTC)


async def seed_rent_and_salary(session, balance: str) -> None:
    """Six months of rent on the 1st and salary on the 28th, ending with `balance` today."""
    account = await add_account(session)
    await add_balance(session, account, balance, AS_OF)
    await add_transactions(
        session, account, *[(on(m, 1), "-800") for m in range(6, 12)], category="DIRECT_DEBIT"
    )
    await add_transactions(
        session, account, *[(on(m, 28), "2000") for m in range(6, 12)], category="CREDIT"
    )


async def test_forecast_follows_the_scheduled_payments(client, session):
    await seed_rent_and_salary(session, "1000")

    body = (await client.get("/api/forecast", params={"days": 31})).json()

    assert body["as_of"] == "2026-11-30"
    assert len(body["days"]) == 31
    assert [(s["day"], s["amount"]) for s in body["scheduled"]] == [
        ("2026-12-01", "-800.0000"),
        ("2026-12-28", "2000.0000"),
    ]
    assert body["days"][0]["balance"] == "200.00"  # rent left on 1 Dec
    assert body["lowest"]["day"] == "2026-12-01"
    assert body["goes_below_zero"] is False
    # Each payment says which account it comes from and what kind of payment it is.
    account_id = await session.scalar(select(Account.id))
    assert [(s["account_id"], s["category"]) for s in body["scheduled"]] == [
        (account_id, "DIRECT_DEBIT"),
        (account_id, "CREDIT"),
    ]


async def test_forecast_warns_when_the_balance_would_go_below_zero(client, session):
    await seed_rent_and_salary(session, "500")

    body = (await client.get("/api/forecast")).json()

    assert body["goes_below_zero"] is True
    assert body["lowest"] == {"day": "2026-12-01", "balance": "-300.00", "low": None, "high": None}


async def test_the_total_adds_up_every_account(client, session):
    current = await add_account(session, name="Current")
    savings = await add_account(session, name="Savings")
    await add_balance(session, current, "200", AS_OF)
    await add_balance(session, savings, "5800", AS_OF)
    # £800 moved from current to savings: out of one, into the other.
    await add_transactions(session, current, (on(11, 2), "-800"))
    await add_transactions(session, savings, (on(11, 2), "800"))

    body = (await client.get("/api/forecast")).json()

    assert body["starting_balance"] == "6000.0000"


async def test_the_forecast_is_reused_until_the_next_sync(client, session):
    await seed_rent_and_salary(session, "1000")
    first = (await client.get("/api/forecast")).json()
    # A new balance appears without a sync bumping the version: the stored forecast is served.
    account_id = await session.scalar(select(Account.id))
    await add_balance(session, account_id, "400", AS_OF + timedelta(hours=1))
    assert (await client.get("/api/forecast")).json() == first

    await session.execute(update(Connection).values(updated_at=func.now()))  # what a sync does
    await session.commit()

    assert (await client.get("/api/forecast")).json()["starting_balance"] == "400.0000"


@pytest.mark.parametrize(
    ("params", "status"),
    [({}, 404), ({"days": 0}, 422), ({"days": 91}, 422), ({"currency": "gbp"}, 422)],
    ids=["no-synced-data", "days-zero", "days-too-many", "currency-not-a-code"],
)
async def test_bad_requests_are_rejected(client, params, status):
    assert (await client.get("/api/forecast", params=params)).status_code == status


async def test_the_forecast_shows_net_worth_with_investments_at_market_value(client, session):
    await seed_rent_and_salary(session, "1000")
    shares = await add_account(session, bank="Trading 212", name="Invest", kind="investment")
    await add_transactions(session, shares, (on(10, 1), "500"))  # £500 paid in
    await add_balance(session, shares, "650", AS_OF)  # worth £650 today
    session.add(PortfolioValue(account_id=shares, day=on(11, 20).date(), value=600, cash=0))
    await session.commit()

    body = (await client.get("/api/forecast")).json()

    # £1,000 in the bank plus £650 of shares; £150 of it is gain, held flat ahead.
    assert (body["starting_balance"], body["market_gain"]) == ("1650.0000", "150.0000")
    assert body["days"][0]["balance"] == "850.00"  # rent of £800 leaves on 1 Dec
    # Days after the last stored value (20 November) take today's gain, so the past meets the start:
    # nothing was paid in or out on the 30th.
    by_day = {d["day"]: float(d["balance"]) for d in body["history"]}
    assert float(body["starting_balance"]) == by_day["2026-11-29"]


async def test_recent_history_follows_the_investment_values_synced_each_day(client, session):
    bank = await add_account(session)
    await add_balance(session, bank, "1000", AS_OF)
    await add_transactions(session, bank, (on(6, 1), "1000"))
    shares = await add_account(session, bank="Trading 212", name="Invest", kind="investment")
    await add_transactions(session, shares, (on(10, 1), "500"), (on(11, 28), "100"))
    session.add(PortfolioValue(account_id=shares, day=on(11, 20).date(), value=600, cash=0))
    await add_balance(session, shares, "590", on(11, 27))
    await add_balance(
        session, shares, "580", on(11, 27) + timedelta(hours=6)
    )  # the day's last wins
    await add_balance(session, shares, "720", on(11, 29))  # £100 of the rise was paid in
    await add_balance(session, shares, "750", AS_OF)

    body = (await client.get("/api/forecast")).json()

    by_day = {d["day"]: float(d["balance"]) for d in body["history"]}
    recent = [by_day[f"2026-11-{day}"] for day in (20, 26, 27, 28, 29)]
    # The 26th and 28th had no sync, so they take the gain of the day after.
    assert recent == [1600, 1580, 1580, 1720, 1720]
    assert float(body["starting_balance"]) == 1750


async def test_the_forecast_starts_at_todays_worth_when_the_bank_data_is_a_day_behind(
    client, session
):
    await seed_rent_and_salary(session, "1000")
    shares = await add_account(session, bank="Trading 212", name="Invest", kind="investment")
    await add_transactions(session, shares, (on(10, 1), "500"))
    # Stored values stop on 20 November (worth £600); the shares' balance is a day newer than the
    # bank data (worth £650 on 1 December).
    await add_balance(session, shares, "650", AS_OF + timedelta(days=1))
    session.add(PortfolioValue(account_id=shares, day=on(11, 20).date(), value=600, cash=0))
    await session.commit()

    body = (await client.get("/api/forecast")).json()

    # Today's £150 gain, not the £100 of 20 November carried forward.
    assert (body["starting_balance"], body["market_gain"]) == ("1650.0000", "150.0000")


async def test_the_forecast_comes_with_up_to_a_year_of_history(client, session):
    await seed_rent_and_salary(session, "1000")

    history = (await client.get("/api/forecast")).json()["history"]
    preview = (await client.get("/api/public/preview")).json()["forecast"]["history"]

    # Every day since the first transaction (1 June); the public preview keeps only the last 60.
    assert (history[0]["day"], history[-1]["day"]) == ("2026-06-01", "2026-11-29")
    assert len(preview) == 60
    # Salary of £2,000 landed on 28 November, so the 27th was £2,000 lower.
    by_day = {d["day"]: float(d["balance"]) for d in history}
    assert by_day["2026-11-28"] - by_day["2026-11-27"] == 2000


async def test_the_forecast_says_when_the_data_last_synced(client, session):
    await seed_rent_and_salary(session, "1000")
    synced = datetime(2026, 11, 30, 18, tzinfo=UTC)
    await session.execute(update(Connection).values(last_synced_at=synced))
    await session.commit()

    forecast = (await client.get("/api/forecast")).json()
    preview = (await client.get("/api/public/preview")).json()

    assert forecast["synced_at"] == preview["synced_at"] == "2026-11-30T18:00:00Z"
