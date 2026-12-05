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

    [result] = (await client.post("/sync")).json()

    assert (result["bank"], result["status"], result["transactions"]) == (
        "Trading 212",
        "synced",
        3,
    )
    expected = "Basic " + base64.b64encode(b"key-1:secret-1").decode()
    assert routes["summary"].calls.last.request.headers["authorization"] == expected
    assert routes["first"].call_count == 2  # both pages
    account = await session.scalar(select(Account))
    assert account.kind == "investment"
    amounts = await session.scalars(select(Transaction.amount).order_by(Transaction.booked_at))
    assert [str(a) for a in amounts] == ["500.0000", "-100.0000", "-1.0000"]  # out is negative
    assert str(await session.scalar(select(BalanceSnapshot.current))) == "9999.0000"


@respx.mock
async def test_syncing_twice_does_not_duplicate(client, session, trading212):
    mock_account()

    await client.post("/sync")
    await client.post("/sync")

    assert len((await session.scalars(select(Transaction))).all()) == 3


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

    [result] = (await client.post("/sync")).json()

    assert result["status"] == status
    assert message in result["message"]


async def test_without_an_api_key_trading212_is_not_synced(client):
    assert (await client.post("/sync")).json() == []


@respx.mock
async def test_forecast_counts_money_moved_to_trading212_not_its_market_value(
    client, session, http
):
    bank = await add_account(session, name="Current")
    await add_balance(session, bank, "1000", datetime(2026, 11, 30, 12, tzinfo=UTC))
    # The £500 deposit leaves the bank on the day Trading 212 receives it.
    await add_transactions(session, bank, (datetime(2026, 11, 2, 9, tzinfo=UTC), "-500"))
    mock_account(total_value=9999.0)
    await sync_trading212(session, Trading212Client(http, "key-1", "secret-1", DEMO_URL))

    body = (await client.get("/forecast")).json()

    # Bank £1,000 plus the £399 net moved to Trading 212 (500 − 100 − 1); market value ignored.
    assert body["starting_balance"] == "1399.0000"
