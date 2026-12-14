"""GET /summary: one month's money in and out per currency, spending by category, balances."""

from datetime import UTC, datetime

import pytest

from app.services.summary import month_bounds
from tests.seed import add_account, add_balance, add_transactions

pytestmark = pytest.mark.anyio


def at(month: int, day: int) -> datetime:
    """Noon UTC on the given day of 2026."""
    return datetime(2026, month, day, 12, tzinfo=UTC)


async def test_month_totals_and_categories(client, session):
    gbp = await add_account(session, name="Current")
    await add_balance(session, gbp, "500.00", at(11, 30))
    await add_transactions(session, gbp, (at(11, 2), "2000.00"), category="CREDIT")  # salary
    await add_transactions(session, gbp, (at(11, 3), "-40.00"), (at(11, 4), "-10.00"))
    await add_transactions(session, gbp, (at(11, 5), "-100.00"), category="DIRECT_DEBIT")
    await add_transactions(session, gbp, (at(11, 29), "-5.00"), pending=True)  # spent already
    await add_transactions(session, gbp, (at(10, 31), "-999.00"), (at(12, 1), "-999.00"))

    body = (await client.get("/api/summary", params={"month": "2026-11"})).json()

    assert body["month"] == "2026-11"
    [summary] = body["currencies"]
    assert (summary["money_in"], summary["money_out"], summary["net"]) == (
        "2000.0000",
        "-155.0000",
        "1845.0000",
    )
    assert summary["balance"] == "500.0000"
    assert [(c["category"], c["total"], c["count"]) for c in summary["spending_by_category"]] == [
        ("DIRECT_DEBIT", "-100.0000", 1),  # biggest spend first
        ("PURCHASE", "-55.0000", 3),
    ]


async def test_currencies_are_never_added_together(client, session):
    gbp = await add_account(session, name="Current")
    eur = await add_account(session, name="Euro", currency="EUR")
    await add_transactions(session, gbp, (at(11, 3), "-10"))
    await add_transactions(session, eur, (at(11, 3), "-20"), currency="EUR")

    body = (await client.get("/api/summary", params={"month": "2026-11"})).json()

    assert {c["currency"]: c["money_out"] for c in body["currencies"]} == {
        "EUR": "-20.0000",
        "GBP": "-10.0000",
    }


async def test_investments_are_kept_apart_from_cash(client, session):
    bank = await add_account(session, name="Current")
    shares = await add_account(session, name="Trading 212", kind="investment")
    await add_balance(session, bank, "500.00", at(11, 30))
    await add_balance(session, shares, "9000.00", at(11, 30))

    [summary] = (await client.get("/api/summary", params={"month": "2026-11"})).json()["currencies"]

    assert (summary["balance"], summary["investments"]) == ("500.0000", "9000.0000")


@pytest.mark.parametrize("month", ["2026-13", "2026-1", "nov"])
async def test_invalid_month_is_rejected(client, month):
    assert (await client.get("/api/summary", params={"month": month})).status_code == 422


def test_december_ends_at_new_year():
    assert month_bounds(datetime(2026, 12, 1).date()) == (
        datetime(2026, 12, 1, tzinfo=UTC),
        datetime(2027, 1, 1, tzinfo=UTC),
    )
