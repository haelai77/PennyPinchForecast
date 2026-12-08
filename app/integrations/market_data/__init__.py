"""Free public market data: daily share prices (Yahoo), currency rates (ECB via Frankfurter) and
ISIN → exchange ticker lookups (OpenFIGI). None of them need an API key.
"""

from app.integrations.market_data.errors import MarketDataError
from app.integrations.market_data.frankfurter import gbp_rates
from app.integrations.market_data.openfigi import yahoo_symbols
from app.integrations.market_data.yahoo import daily_closes

__all__ = ["MarketDataError", "daily_closes", "gbp_rates", "yahoo_symbols"]
