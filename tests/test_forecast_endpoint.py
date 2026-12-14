"""GET /forecast: the baseline on the total across accounts, with the payments behind it."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update

from app.models import Account, Connection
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


async def test_the_public_preview_has_the_shape_but_no_amounts(client, session):
    await seed_rent_and_salary(session, "1000")
    forecast = (await client.get("/api/forecast")).json()

    preview = (await client.get("/api/public/forecast-preview")).json()

    assert set(preview) == {"start", "rules", "chronos"}
    line = preview["rules"]["balance"]
    assert len(line) == len(forecast["days"])
    assert min(line) == 0 and max(line) == 1  # range here is None, so the line spans the scale
    # Same ups and downs as the real forecast, on the 0–1 scale.
    real = [float(d["balance"]) for d in forecast["days"]]
    assert [round((v - min(real)) / (max(real) - min(real)), 3) for v in real] == line
