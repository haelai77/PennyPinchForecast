"""Turn Trading 212 tickers into Yahoo Finance symbols, by ISIN, using OpenFIGI (no key).

Trading 212's tickers are its own (e.g. VWRPl_EQ); the ISIN plus the exchange gives the real
ticker, which also survives renames (FB → META).
"""

import httpx

from app.integrations.market_data.errors import MarketDataError

MAPPING_URL = "https://api.openfigi.com/v3/mapping"
BATCH = 10  # the most ISINs per request without an API key
# Trading 212 ticker ending → (OpenFIGI exchange code, Yahoo suffix)
EXCHANGES = {"_US_EQ": ("US", ""), "l_EQ": ("LN", ".L"), "d_EQ": ("GY", ".DE")}


async def yahoo_symbols(http: httpx.AsyncClient, isins: dict[str, str]) -> dict[str, str]:
    """{Trading 212 ticker: Yahoo symbol} for {Trading 212 ticker: ISIN}."""
    tickers = list(isins)
    symbols = {}
    for i in range(0, len(tickers), BATCH):
        batch = tickers[i : i + BATCH]
        jobs = [
            {"idType": "ID_ISIN", "idValue": isins[t], "exchCode": _exchange(t)[1]} for t in batch
        ]
        try:
            response = await http.post(MAPPING_URL, json=jobs)
            response.raise_for_status()
            answers = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise MarketDataError("OpenFIGI lookup failed.") from exc
        for ticker, answer in zip(batch, answers, strict=True):
            symbols[ticker] = _pick(ticker, answer)
    return symbols


def _exchange(ticker: str) -> tuple[str, str, str]:
    """(Trading 212 ending, OpenFIGI exchange code, Yahoo suffix) for a Trading 212 ticker."""
    for ending, (code, suffix) in EXCHANGES.items():
        if ticker.endswith(ending):
            return ending, code, suffix
    raise MarketDataError(f"Don't know which exchange {ticker} trades on.")


def _pick(ticker: str, answer: dict) -> str:
    """The matching ticker (several share classes can share an ISIN), plus Yahoo's suffix."""
    candidates = [row["ticker"] for row in answer.get("data", [])]
    if not candidates:
        raise MarketDataError(f"OpenFIGI doesn't know {ticker}.")
    ending, _, suffix = _exchange(ticker)
    own = ticker.removesuffix(ending)  # VWRPl_EQ → VWRP, FB_US_EQ → FB
    chosen = own if own in candidates else candidates[0]  # FB isn't listed: META is
    return chosen.replace("/", "-") + suffix  # BRK/B → BRK-B on Yahoo
