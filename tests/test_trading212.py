"""Trading 212 sync: cash movements and account value, read with an API key; and how the forecast
treats an investment account (money moved there, not market value)."""

import base64
from datetime import UTC, datetime

import httpx
import pytest
import respx
from sqlalchemy import select

from app.dependencies import get_trading212_client
from app.integrations.trading212 import Trading212Client
from app.integrations.trading212.client import DEMO_URL
from app.main import app
from app.models import Account, BalanceSnapshot, Transaction
from app.services.trading212 import sync_trading212
from tests.seed import add_account, add_balance, add_transactions

pytestmark = pytest.mark.anyio

SUMMARY_URL = f"{DEMO_URL}/api/v0/equity/account/summary"
MOVEMENTS_URL = f"{DEMO_URL}/api/v0/equity/history/transactions"


def movement(reference: str, kind: str, amount: float, day: int) -> dict:
    """One item of Trading 212's transaction history."""
    return {
        "reference": reference,
        "type": kind,
        "amount": amount,
        "currency": "GBP",
        "dateTime": f"2026-11-{day:02d}T10:00:00Z",
    }


@pytest.fixture
def trading212(http):
    """Let POST /sync use a Trading 212 client for the demo API."""
    app.dependency_overrides[get_trading212_client] = lambda: Trading212Client(
        http, "key-1", "secret-1", DEMO_URL
    )
    yield
    app.dependency_overrides.pop(get_trading212_client, None)


def mock_account(total_value: float = 9999.0) -> dict[str, respx.Route]:
    """A demo account worth `total_value`, with its history split over two pages."""
    summary = {
        "id": 42,
        "currency": "GBP",
        "totalValue": total_value,
        "cash": {"availableToTrade": 12.5},
    }
    first = {
        "items": [movement("r1", "DEPOSIT", 500, 2), movement("r2", "WITHDRAW", 100, 20)],
        "nextPagePath": "/api/v0/equity/history/transactions?limit=50&cursor=abc",
    }
    second = {"items": [movement("r3", "FEE", 1, 21)], "nextPagePath": None}
    fund = {
        "ticker": "FWRGl_EQ",
        "isin": "IE000716YHJ7",
        "currency": "GBX",
        "name": "FTSE All-World",
    }
    bought = {
        "order": {"side": "BUY", "instrument": fund},
        "fill": {
            "id": 7,
            "quantity": 2.5,
            "type": "TRADE",
            "filledAt": "2026-11-03T10:00:00Z",
            "walletImpact": {"netValue": 250},
        },
    }
    cancelled = {"order": {"side": "BUY", "instrument": fund}, "fill": None}
    dividend = {
        "reference": "v1",
        "ticker": "VWRPl_EQ",
        "amount": 4,
        "paidOn": "2026-11-25T10:00:00Z",
    }
    history = f"{DEMO_URL}/api/v0/equity/history"
    respx.get(url__startswith=f"{history}/orders").mock(
        return_value=httpx.Response(200, json={"items": [bought, cancelled], "nextPagePath": None})
    )
    respx.get(url__startswith=f"{history}/dividends").mock(
        return_value=httpx.Response(200, json={"items": [dividend], "nextPagePath": None})
    )
    return {
        "summary": respx.get(SUMMARY_URL).mock(return_value=httpx.Response(200, json=summary)),
        "first": respx.get(MOVEMENTS_URL, params={"limit": "50"}).mock(
            side_effect=lambda request: httpx.Response(
                200, json=second if "cursor" in request.url.params else first
            )
        ),
    }


@respx.mock
async def test_sync_stores_the_account_value_and_every_cash_movement(client, session, trading212):
    routes = mock_account()

    [result] = (await client.post("/api/sync")).json()

    assert (result["bank"], result["status"], result["transactions"]) == (
        "Trading 212",
        "synced",
        5,
    )
    expected = "Basic " + base64.b64encode(b"key-1:secret-1").decode()
    assert routes["summary"].calls.last.request.headers["authorization"] == expected
    assert routes["first"].call_count == 2  # both pages
    account = await session.scalar(select(Account))
    assert account.kind == "investment"
    rows = await session.execute(
        select(Transaction.description, Transaction.amount, Transaction.category).order_by(
            Transaction.booked_at
        )
    )
    assert [(d, str(a), c) for d, a, c in rows] == [
        ("Trading 212 deposit", "500.0000", "TRANSFER"),
        ("Buy 2.5 × FWRG (FTSE All-World)", "-250.0000", "TRADE"),  # cash into shares
        ("Trading 212 withdraw", "-100.0000", "TRANSFER"),
        ("Trading 212 fee", "-1.0000", "FEE"),
        ("Dividend from VWRP", "4.0000", "DIVIDEND"),
    ]
    assert str(await session.scalar(select(BalanceSnapshot.current))) == "9999.0000"


@respx.mock
async def test_syncing_twice_does_not_duplicate(client, session, trading212):
    mock_account()

    await client.post("/api/sync")
    await client.post("/api/sync")

    assert len((await session.scalars(select(Transaction))).all()) == 5


@respx.mock
@pytest.mark.parametrize(
    ("response", "status", "message"),
    [
        (httpx.Response(401), "failed", "wrong API key"),
        (httpx.Response(403), "failed", "permission is missing"),
        (httpx.Response(429), "unavailable", "busy or down"),
    ],
    ids=["wrong-key", "missing-permission", "rate-limited"],
)
async def test_trading212_problems_are_reported_per_account(
    client, trading212, response, status, message
):
    respx.get(SUMMARY_URL).mock(return_value=response)

    [result] = (await client.post("/api/sync")).json()

    assert result["status"] == status
    assert message in result["message"]


async def test_without_an_api_key_trading212_is_not_synced(client):
    assert (await client.post("/api/sync")).json() == []


@respx.mock
async def test_forecast_counts_trading212_at_market_value(client, session, http):
    bank = await add_account(session, name="Current")
    await add_balance(session, bank, "1000", datetime(2026, 11, 30, 12, tzinfo=UTC))
    # The £500 deposit leaves the bank on the day Trading 212 receives it.
    await add_transactions(session, bank, (datetime(2026, 11, 2, 9, tzinfo=UTC), "-500"))
    mock_account(total_value=9999.0)
    await sync_trading212(session, Trading212Client(http, "key-1", "secret-1", DEMO_URL))

    body = (await client.get("/api/forecast")).json()

    # Bank £1,000 plus the account's £9,999 market value. Of that, £403 was moved in
    # (500 − 100 − 1 + 4 dividend; the £250 buy only turns cash into shares) and the rest is gain.
    assert body["starting_balance"] == "10999.0000"
    assert body["market_gain"] == "9596.0000"


@respx.mock
async def test_trades_are_not_money_in_or_out_in_the_summary(client, trading212):
    mock_account()
    await client.post("/api/sync")

    [month] = (await client.get("/api/summary", params={"month": "2026-11"})).json()["currencies"]

    assert (month["money_in"], month["money_out"]) == ("504.0000", "-101.0000")  # no −250 buy
