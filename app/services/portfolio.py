"""Rebuilding the Trading 212 account's value for every day since the first deposit.

Trading 212 only reports today's value, so the history is rebuilt: replay every order, dividend
and cash movement into daily holdings, price them with Yahoo closes and ECB currency rates, then
check the last day against Trading 212's live value and positions.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations import market_data
from app.integrations.trading212 import Order, Position, Trading212Client
from app.models import Provider
from app.portfolio.ledger import Trade, replay
from app.portfolio.valuation import value_each_day
from app.repositories import accounts as accounts_repo
from app.repositories import connections as connections_repo
from app.repositories import portfolio_values as portfolio_repo
from app.services.trading212 import signed_amount, trade_cash

PRICE_LEAD = timedelta(days=7)  # fetch a week early, so the first day has a price to carry
SHARE_TOLERANCE = Decimal("0.000001")


class PortfolioNotSynced(Exception):
    """There's no Trading 212 account in the database yet: run POST /sync first."""


@dataclass(frozen=True)
class RebuildResult:
    """The outcome of rebuilding an investment account's daily values."""

    account_id: int
    first_day: date
    last_day: date
    days: int
    rebuilt_value: Decimal  # the last day's rebuilt value
    live_value: Decimal  # what Trading 212 says the account is worth now
    holdings_mismatches: list[str]  # empty when rebuilt shares equal Trading 212's positions


async def rebuild_trading212(
    session: AsyncSession, client: Trading212Client, http: httpx.AsyncClient, today: date | None
) -> RebuildResult:
    """Rebuild and store the daily values, then commit. Raises PortfolioNotSynced,
    Trading212Error or MarketDataError."""
    account_id = await accounts_repo.find_account(session, Provider.TRADING212)
    if account_id is None:
        raise PortfolioNotSynced("Sync Trading 212 first (POST /sync).")
    today = today or datetime.now(UTC).date()

    summary = await client.account_summary()
    filled = [o for o in await client.orders() if o.fill is not None]  # skip cancelled orders
    cash_flows = [(m.date_time.date(), signed_amount(m)) for m in await client.cash_movements()]
    cash_flows += [(d.paid_on.date(), d.amount) for d in await client.dividends()]
    positions = await client.positions()

    trades = [_trade(o) for o in filled]
    first_day = min([t.day for t in trades] + [day for day, _ in cash_flows])
    days = [first_day + timedelta(days=n) for n in range((today - first_day).days + 1)]
    holdings = replay(trades, cash_flows, days)

    instruments = {o.order.instrument.ticker: o.order.instrument.isin for o in filled}
    symbols = await market_data.yahoo_symbols(http, instruments)
    closes, currencies = {}, {}
    for ticker, symbol in symbols.items():
        currencies[ticker], closes[ticker] = await market_data.daily_closes(
            http, symbol, first_day - PRICE_LEAD, today
        )
    rates = await market_data.gbp_rates(http, currencies.values(), first_day - PRICE_LEAD, today)
    values = value_each_day(holdings, closes, currencies, rates)

    await portfolio_repo.replace_values(session, account_id, values)
    await connections_repo.mark_changed(session, account_id)  # the forecast uses these values
    await session.commit()
    return RebuildResult(
        account_id=account_id,
        first_day=first_day,
        last_day=today,
        days=len(values),
        rebuilt_value=values[-1].value,
        live_value=summary.total_value,
        holdings_mismatches=_compare(holdings[today].shares, positions),
    )


def _trade(o: Order) -> Trade:
    """A filled order as shares and cash. Splits and other non-trade fills move shares only."""
    fill = o.fill
    assert fill is not None
    cash = trade_cash(o) if fill.type == "TRADE" else Decimal(0)
    return Trade(fill.filled_at.date(), o.order.instrument.ticker, fill.quantity, cash)


def _compare(rebuilt: dict[str, Decimal], positions: list[Position]) -> list[str]:
    """Holdings where the rebuilt shares differ from what Trading 212 holds now."""
    live = {p.instrument.ticker: p.quantity for p in positions}
    return [
        f"{ticker}: rebuilt {rebuilt.get(ticker, 0)}, Trading 212 {live.get(ticker, 0)}"
        for ticker in sorted(set(rebuilt) | set(live))
        if abs(rebuilt.get(ticker, Decimal(0)) - live.get(ticker, Decimal(0))) > SHARE_TOLERANCE
    ]
