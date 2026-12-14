"""Calls to the Trading 212 Public API with your API key and secret (HTTP Basic auth).

Create the key in the Trading 212 app with read permissions only: account and
history:transactions. Live and demo accounts have separate keys and base URLs.
"""

import httpx
from pydantic import TypeAdapter, ValidationError

from app.integrations.trading212.errors import Trading212Rejected, Trading212Unavailable
from app.integrations.trading212.schemas import (
    AccountSummary,
    CashMovement,
    Dividend,
    Order,
    Page,
    Position,
)

LIVE_URL = "https://live.trading212.com"
DEMO_URL = "https://demo.trading212.com"
PAGE_SIZE = 50  # the API's maximum


class Trading212Client:
    """Reads one Trading 212 account."""

    def __init__(
        self, http: httpx.AsyncClient, api_key: str, api_secret: str, base_url: str = LIVE_URL
    ) -> None:
        """Share the app's HTTP client and sign every request with the API key and secret."""
        self._http = http
        self._auth = httpx.BasicAuth(api_key, api_secret)
        self._base_url = base_url

    async def account_summary(self) -> AccountSummary:
        """The account's number, currency, total value and free cash."""
        return await self._get("/api/v0/equity/account/summary", AccountSummary)

    async def cash_movements(self) -> list[CashMovement]:
        """Every deposit, withdrawal, fee and interest payment."""
        return await self._all_pages("/api/v0/equity/history/transactions", CashMovement)

    async def orders(self) -> list[Order]:
        """Every order, filled or not. Needs the history:orders permission."""
        return await self._all_pages("/api/v0/equity/history/orders", Order)

    async def dividends(self) -> list[Dividend]:
        """Every dividend paid. Needs the history:dividends permission."""
        return await self._all_pages("/api/v0/equity/history/dividends", Dividend)

    async def positions(self) -> list[Position]:
        """What the account holds right now. Needs the portfolio permission."""
        return await self._get("/api/v0/equity/positions", list[Position])

    async def _all_pages[T](self, path: str, item: type[T]) -> list[T]:
        """Follow a history endpoint's pages to the end and return every item."""
        items: list[T] = []
        next_path: str | None = f"{path}?limit={PAGE_SIZE}"
        while next_path:
            page = await self._get(next_path, Page[item])
            items.extend(page.items)
            next_path = page.next_page_path  # the whole next path, cursor included
        return items

    async def _get[M](self, path: str, schema: type[M]) -> M:
        """GET a path and validate the body as `schema`, mapping failures to Trading 212 errors."""
        try:
            response = await self._http.get(self._base_url + path, auth=self._auth)
        except httpx.RequestError as exc:
            raise Trading212Unavailable(f"Could not reach Trading 212 ({path}).") from exc
        if response.status_code == 429 or response.is_server_error:
            raise Trading212Unavailable(
                f"Trading 212 is busy or down: HTTP {response.status_code}."
            )
        if not response.is_success:
            raise Trading212Rejected(response.status_code)
        try:
            return TypeAdapter(schema).validate_json(response.content)
        except ValidationError as exc:
            raise Trading212Unavailable(f"Unexpected Trading 212 response from {path}.") from exc
