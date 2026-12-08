"""Yahoo prices (pence and splits), ECB currency rates, and ISIN → Yahoo symbol lookups."""

from datetime import UTC, date, datetime
from decimal import Decimal

import httpx
import pytest
import respx

from app.integrations.market_data import MarketDataError, daily_closes, gbp_rates, yahoo_symbols
from app.integrations.market_data.openfigi import MAPPING_URL

pytestmark = pytest.mark.anyio


def stamp(day: date) -> int:
    """Unix seconds at 14:30 UTC on `day`, like Yahoo's daily candles."""
    return int(datetime(day.year, day.month, day.day, 14, 30, tzinfo=UTC).timestamp())


def chart(currency: str, days: list[date], closes: list[float], splits: dict | None = None):
    """A Yahoo chart response."""
    result = {
        "meta": {"currency": currency},
        "timestamp": [stamp(d) for d in days],
        "indicators": {"quote": [{"close": closes}]},
    }
    if splits:
        result["events"] = {"splits": splits}
    return httpx.Response(200, json={"chart": {"result": [result]}})


@respx.mock
async def test_pence_become_pounds(http):
    respx.get(url__startswith="https://query1.finance.yahoo.com").mock(
        return_value=chart("GBp", [date(2026, 1, 5)], [1234.0])
    )

    currency, prices = await daily_closes(http, "FWRG.L", date(2026, 1, 5), date(2026, 1, 5))

    assert (currency, prices) == ("GBP", {date(2026, 1, 5): Decimal("12.34")})


@respx.mock
async def test_split_adjusted_closes_are_turned_back_into_traded_prices(http):
    days = [date(2024, 6, 7), date(2024, 6, 10)]
    split = {"1": {"date": stamp(date(2024, 6, 10)), "numerator": 10.0, "denominator": 1.0}}
    respx.get(url__startswith="https://query1.finance.yahoo.com").mock(
        return_value=chart("USD", days, [120.0, 121.0], split)
    )

    _, prices = await daily_closes(http, "NVDA", days[0], days[1])

    assert prices == {days[0]: Decimal("1200.0"), days[1]: Decimal("121.0")}  # 10-for-1


@respx.mock
async def test_ecb_rates_are_units_per_pound(http):
    respx.get(url__startswith="https://api.frankfurter.dev").mock(
        return_value=httpx.Response(200, json={"rates": {"2026-01-05": {"USD": 1.25}}})
    )

    rates = await gbp_rates(http, ["USD", "GBP"], date(2026, 1, 5), date(2026, 1, 5))

    assert rates == {"USD": {date(2026, 1, 5): Decimal("1.25")}}


@respx.mock
async def test_isins_map_to_yahoo_symbols_by_exchange(http):
    respx.post(MAPPING_URL).mock(
        return_value=httpx.Response(
            200,
            json=[
                {"data": [{"ticker": "META"}]},  # FB was renamed
                {"data": [{"ticker": "FWRA"}, {"ticker": "FWRG"}]},  # two share classes
                {"data": [{"ticker": "ADS"}]},
            ],
        )
    )

    symbols = await yahoo_symbols(
        http, {"FB_US_EQ": "US30303M1027", "FWRGl_EQ": "IE000716YHJ7", "ADSd_EQ": "DE000A1EWWW0"}
    )

    assert symbols == {"FB_US_EQ": "META", "FWRGl_EQ": "FWRG.L", "ADSd_EQ": "ADS.DE"}


async def test_an_unknown_exchange_is_an_error(http):
    with pytest.raises(MarketDataError, match="exchange"):
        await yahoo_symbols(http, {"XYZ_JP_EQ": "JP0000000000"})
