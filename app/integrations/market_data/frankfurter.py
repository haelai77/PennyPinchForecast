"""Daily currency rates from the European Central Bank, served by Frankfurter (no key)."""

from collections.abc import Iterable
from datetime import date
from decimal import Decimal

import httpx

from app.integrations.market_data.errors import MarketDataError

RATES_URL = "https://api.frankfurter.dev/v1/{start}..{end}"


async def gbp_rates(
    http: httpx.AsyncClient, currencies: Iterable[str], start: date, end: date
) -> dict[str, dict[date, Decimal]]:
    """{currency: {day: units per £1}} on working days. Weekends and holidays have no rate."""
    wanted = sorted(set(currencies) - {"GBP"})
    if not wanted:
        return {}
    url = RATES_URL.format(start=start.isoformat(), end=end.isoformat())
    try:
        response = await http.get(url, params={"base": "GBP", "symbols": ",".join(wanted)})
        response.raise_for_status()
        by_day = response.json()["rates"]
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        raise MarketDataError("No currency rates from Frankfurter.") from exc

    rates: dict[str, dict[date, Decimal]] = {currency: {} for currency in wanted}
    for day, values in by_day.items():
        for currency, rate in values.items():
            rates[currency][date.fromisoformat(day)] = Decimal(str(rate))
    return rates
