"""Rebuilding the Trading 212 history end to end: Trading 212, prices and rates are faked."""

from datetime import UTC, date, datetime

import httpx
import pytest
import respx
from sqlalchemy import update

from app.dependencies import get_trading212_client
from app.integrations.market_data.openfigi import MAPPING_URL
from app.integrations.trading212 import Trading212Client
from app.integrations.trading212.client import DEMO_URL
from app.main import app
from app.models import AccountKind, Connection, Provider
from app.repositories import accounts as accounts_repo
from app.repositories import connections as connections_repo
from app.services.portfolio import rebuild_trading212
from tests.test_market_data import chart

pytestmark = pytest.mark.anyio

MON, FRI = date(2026, 1, 5), date(2026, 1, 9)
WEEK = [date(2026, 1, d) for d in range(5, 10)]
API = f"{DEMO_URL}/api/v0/equity"


async def add_trading212_account(session) -> int:
    """The account a first POST /sync would have created."""
    connection = await connections_repo.get_or_create_tokenless_connection(
        session, Provider.TRADING212, "trading212-42", "Trading 212"
    )
    account = accounts_repo.AccountValues(
        "42", AccountKind.INVESTMENT, "INVEST", "T212", "GBP", None
    )
    [account_id] = (await accounts_repo.upsert_accounts(session, connection, [account])).values()
    await session.commit()
    return account_id


def page(*items) -> httpx.Response:
    """One (last) page of a Trading 212 history endpoint."""
    return httpx.Response(200, json={"items": list(items), "nextPagePath": None})


def mock_everything(held: float = 10, total_value: float = 505) -> None:
    """Deposit £500, buy 10 Apple for £400 on Monday, £5 dividend on Wednesday; Apple at $50."""
    apple = {"ticker": "AAPL_US_EQ", "isin": "US0378331005", "currency": "USD"}
    bought = {
        "order": {"side": "BUY", "instrument": apple},
        "fill": {
            "id": 1,
            "quantity": 10,
            "type": "TRADE",
            "filledAt": "2026-01-05T15:00:00Z",
            "walletImpact": {"netValue": 400},
        },
    }
    cancelled = {"order": {"side": "BUY", "instrument": apple}, "fill": None}
    deposit = {
        "reference": "d1",
        "type": "DEPOSIT",
        "amount": 500,
        "currency": "GBP",
        "dateTime": "2026-01-05T09:00:00Z",
    }
    dividend = {
        "reference": "v1",
        "ticker": "AAPL_US_EQ",
        "amount": 5,
        "paidOn": "2026-01-07T10:00:00Z",
    }
    summary = {
        "id": 42,
        "currency": "GBP",
        "totalValue": total_value,
        "cash": {"availableToTrade": 105},
    }
    respx.get(f"{API}/account/summary").mock(return_value=httpx.Response(200, json=summary))
    respx.get(url__startswith=f"{API}/history/orders").mock(return_value=page(bought, cancelled))
    respx.get(url__startswith=f"{API}/history/transactions").mock(return_value=page(deposit))
    respx.get(url__startswith=f"{API}/history/dividends").mock(return_value=page(dividend))
    respx.get(f"{API}/positions").mock(
        return_value=httpx.Response(200, json=[{"instrument": apple, "quantity": held}])
    )
    respx.post(MAPPING_URL).mock(
        return_value=httpx.Response(200, json=[{"data": [{"ticker": "AAPL"}]}])
    )
    respx.get(url__startswith="https://query1.finance.yahoo.com").mock(
        return_value=chart("USD", WEEK, [50.0] * 5)
    )
    respx.get(url__startswith="https://api.frankfurter.dev").mock(
        return_value=httpx.Response(
            200, json={"rates": {d.isoformat(): {"USD": 1.25} for d in WEEK}}
        )
    )


@respx.mock
async def test_rebuild_values_every_day_and_matches_trading212(session, http, client):
    await add_trading212_account(session)
    mock_everything()

    result = await rebuild_trading212(
        session, Trading212Client(http, "k", "s", DEMO_URL), http, FRI
    )

    assert (result.first_day, result.days, result.holdings_mismatches) == (MON, 5, [])
    assert (result.rebuilt_value, result.live_value) == (505, 505)  # £105 cash + 10 × $50 / 1.25
    history = (await client.get("/api/portfolio/history", params={"from": "2026-01-06"})).json()
    assert [(d["day"], d["value"], d["cash"]) for d in history["days"]][:2] == [
        ("2026-01-06", "500.0000", "100.0000"),
        ("2026-01-07", "505.0000", "105.0000"),  # the dividend lands
    ]


@respx.mock
async def test_a_rebuild_counts_as_a_change_so_the_cached_forecast_is_redone(session, http):
    await add_trading212_account(session)
    await session.execute(update(Connection).values(updated_at=datetime(2026, 1, 1, tzinfo=UTC)))
    mock_everything()

    await rebuild_trading212(session, Trading212Client(http, "k", "s", DEMO_URL), http, FRI)

    assert await connections_repo.latest_change(session) > datetime(2026, 1, 1, tzinfo=UTC)


@respx.mock
async def test_a_holding_that_differs_from_trading212_is_reported(session, http):
    await add_trading212_account(session)
    mock_everything(held=9)

    result = await rebuild_trading212(
        session, Trading212Client(http, "k", "s", DEMO_URL), http, FRI
    )

    assert result.holdings_mismatches == ["AAPL_US_EQ: rebuilt 10, Trading 212 9"]


async def test_rebuild_needs_an_api_key(client):
    assert (await client.post("/api/portfolio/rebuild")).status_code == 404


async def test_rebuild_needs_a_synced_account_first(client, http):
    app.dependency_overrides[get_trading212_client] = lambda: Trading212Client(
        http, "k", "s", DEMO_URL
    )
    try:
        assert (await client.post("/api/portfolio/rebuild")).status_code == 409
    finally:
        app.dependency_overrides.pop(get_trading212_client)
