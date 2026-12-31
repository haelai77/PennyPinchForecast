"""GET /public/preview: the page's shape for logged-out visitors, with nothing private in it."""

import json
from datetime import UTC, datetime

import pytest

from tests.seed import add_account, add_balance, add_transactions

pytestmark = pytest.mark.anyio

AS_OF = datetime(2026, 11, 30, 12, tzinfo=UTC)


def on(month: int, day: int) -> datetime:
    """A time on the given day of 2026."""
    return datetime(2026, month, day, 9, tzinfo=UTC)


async def seed(session) -> int:
    """A current account paying rent on the 1st, £10 for a phone on the 15th and earning salary
    on the 28th, plus a savings account. Returns the current account's id."""
    current = await add_account(session, bank="first direct", name="Everyday")
    await add_balance(session, current, "1000", AS_OF)
    await add_transactions(
        session, current, *[(on(m, 1), "-800") for m in range(6, 12)], category="DIRECT_DEBIT"
    )
    await add_transactions(
        session,
        current,
        *[(on(m, 15), "-10") for m in range(6, 12)],
        category="DIRECT_DEBIT",
        description="Phone Co",
    )
    await add_transactions(
        session, current, *[(on(m, 28), "2000") for m in range(6, 12)], category="CREDIT"
    )
    savings = await add_account(session, bank="Chase", name="Rainy Day")
    await add_balance(session, savings, "3000", AS_OF)
    return current


async def test_the_preview_draws_the_page_without_amounts_or_names(client, session):
    await seed(session)

    body = (await client.get("/api/public/preview")).json()

    assert [(a["bank"], a["share"]) for a in body["accounts"]] == [
        ("Bank 1", 75),
        ("Bank 2", 25),
    ]
    # Rent leaves the current account the day after today; salary arrives on the 28th. The £10
    # phone bill is under a tenth of the salary, so it isn't big.
    assert body["payments"] == [
        {"x": 1, "incoming": False, "big": True, "account": 1},
        {"x": 15, "incoming": False, "big": False, "account": 1},
        {"x": 28, "incoming": True, "big": True, "account": 1},
    ]
    assert body["transaction_count"] == 18
    # None of the real figures, names or dates appear anywhere in it.
    text = json.dumps({k: v for k, v in body.items() if k != "synced_at"})
    private = ["800", "2000", "1000", "3000", "Everyday", "Rainy Day", "Phone", "2026-"]
    for word in [*private, "Chase", "first direct"]:
        assert word not in text


async def test_accounts_at_the_same_bank_share_its_number(client, session):
    for bank, name in [("Chase", "Daily"), ("Chase", "Saver"), ("first direct", "Bills")]:
        await add_account(session, bank=bank, name=name)

    body = (await client.get("/api/public/preview")).json()

    assert [a["bank"] for a in body["accounts"]] == ["Bank 1", "Bank 1", "Bank 2"]


async def test_the_forecast_keeps_its_shape_on_a_0_to_1_scale(client, session):
    await seed(session)
    forecast = (await client.get("/api/forecast")).json()

    shape = (await client.get("/api/public/preview")).json()["forecast"]

    assert set(shape) == {"start", "history", "rules", "chronos"}
    # Same ups and downs as the real forecast and its last 60 days of history.
    real = [float(d["balance"]) for d in forecast["history"][-60:] + forecast["days"]]
    low, high = min(real), max(real)
    assert shape["history"] + shape["rules"]["balance"] == [
        round((v - low) / (high - low), 3) for v in real
    ]


async def test_before_the_first_sync_the_preview_is_empty(client):
    body = (await client.get("/api/public/preview")).json()

    assert body == {
        "forecast": None,
        "accounts": [],
        "payments": [],
        "transaction_count": 0,
        "synced_at": None,
    }
