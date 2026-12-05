"""Calls to the Trading 212 Public API with your API key and secret (HTTP Basic auth).

Create the key in the Trading 212 app with read permissions only: account and
history:transactions. Live and demo accounts have separate keys and base URLs.
"""

import httpx
from pydantic import BaseModel, ValidationError

from app.integrations.trading212.errors import Trading212Rejected, Trading212Unavailable
from app.integrations.trading212.schemas import AccountSummary, CashMovement, CashMovementPage

LIVE_URL = "https://live.trading212.com"
DEMO_URL = "https://demo.trading212.com"
PAGE_SIZE = 50  # the API's maximum


class Trading212Client:
    """Reads one Trading 212 account."""

    def __init__(
        self, http: httpx.AsyncClient, api_key: str, api_secret: str, base_url: str = LIVE_URL
    ) -> None:
        self._http = http
        self._auth = httpx.BasicAuth(api_key, api_secret)
        self._base_url = base_url

    async def account_summary(self) -> AccountSummary:
        """The account's number, currency, total value and free cash."""
        return await self._get("/api/v0/equity/account/summary", AccountSummary)

    async def cash_movements(self) -> list[CashMovement]:
        """Every deposit, withdrawal, fee and interest payment, following the pages to the end."""
        movements: list[CashMovement] = []
        path: str | None = f"/api/v0/equity/history/transactions?limit={PAGE_SIZE}"
        while path:
            page = await self._get(path, CashMovementPage)
            movements.extend(page.items)
            path = page.next_page_path  # the whole next path, cursor included; None at the end
        return movements

    async def _get[M: BaseModel](self, path: str, schema: type[M]) -> M:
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
            return schema.model_validate_json(response.content)
        except ValidationError as exc:
            raise Trading212Unavailable(f"Unexpected Trading 212 response from {path}.") from exc
