"""Daily closing prices from Yahoo Finance's public chart API (no key, unofficial).

Yahoo's closes are already adjusted for later stock splits. They are turned back into the prices
actually traded, so they match the real share counts in the order history.
"""

from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

import httpx

from app.integrations.market_data.errors import MarketDataError

CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
HEADERS = {"User-Agent": "Mozilla/5.0"}  # Yahoo refuses requests without one


async def daily_closes(
    http: httpx.AsyncClient, symbol: str, start: date, end: date
) -> tuple[str, dict[date, Decimal]]:
    """(currency, {day: close}) between two days. Prices quoted in pence come back in pounds."""
    params = {
        "period1": _timestamp(start),
        "period2": _timestamp(end + timedelta(days=1)),
        "interval": "1d",
        "events": "split",
    }
    try:
        response = await http.get(CHART_URL.format(symbol=symbol), params=params, headers=HEADERS)
        response.raise_for_status()
        result = response.json()["chart"]["result"][0]
        currency = result["meta"]["currency"]
        stamps = result.get("timestamp", [])
        closes = result["indicators"]["quote"][0]["close"]
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
        raise MarketDataError(f"No prices from Yahoo for {symbol}.") from exc

    pence = currency == "GBp"  # London prices are often quoted in pence
    splits = _splits(result)
    prices = {}
    for stamp, close in zip(stamps, closes, strict=True):
        if close is None:
            continue  # no trade that day
        day = datetime.fromtimestamp(stamp, UTC).date()
        price = Decimal(str(close)) * _split_factor(splits, day)
        prices[day] = price / 100 if pence else price
    return ("GBP" if pence else currency), prices


def _splits(result: dict) -> list[tuple[date, Decimal]]:
    """Each split's day and ratio, e.g. a 10-for-1 split is 10."""
    raw = result.get("events", {}).get("splits", {}).values()
    return [
        (
            datetime.fromtimestamp(s["date"], UTC).date(),
            Decimal(str(s["numerator"])) / Decimal(str(s["denominator"])),
        )
        for s in raw
    ]


def _split_factor(splits: list[tuple[date, Decimal]], day: date) -> Decimal:
    """How much to multiply a split-adjusted close by to get the price traded on `day`."""
    factor = Decimal(1)
    for split_day, ratio in splits:
        if day < split_day:
            factor *= ratio
    return factor


def _timestamp(day: date) -> int:
    """Midnight UTC at the start of `day`, as Unix seconds."""
    return int(datetime.combine(day, time(), UTC).timestamp())
