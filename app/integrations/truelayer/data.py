"""TrueLayer Data API client, bound to one connection's access token.

Cheap to create: make one per use with a token from `get_valid_access_token()`. It never
refreshes tokens itself, because refreshing needs the connection's database lock.
"""

from datetime import datetime
from http import HTTPStatus

import httpx

from app.integrations.truelayer.errors import TrueLayerBadResponse, TrueLayerUnavailable
from app.integrations.truelayer.http import request_json
from app.integrations.truelayer.schemas import (
    ConnectionMetadata,
    DataResults,
    TrueLayerAccount,
    TrueLayerBalance,
    TrueLayerTransaction,
)

DATA_API_URL = "https://api.truelayer.com/data/v1"
ME_URL = f"{DATA_API_URL}/me"
ACCOUNTS_URL = f"{DATA_API_URL}/accounts"


class TrueLayerDataClient:
    """Reads bank data for one connection."""

    def __init__(
        self, http: httpx.AsyncClient, access_token: str, user_ip: str | None = None
    ) -> None:
        """Share the app's HTTP client and authorise each request with the connection's token.

        `user_ip` tells the bank the user is there, so its limit on background reads doesn't
        apply. Only pass it when the user really started the request.
        """
        self._http = http
        self._headers = {"Authorization": f"Bearer {access_token}"}
        if user_ip:
            self._headers["X-PSU-IP"] = user_ip

    async def me(self) -> ConnectionMetadata:
        """Which bank the token belongs to and when its consent expires."""
        results = await self._get(ME_URL, ConnectionMetadata, "/me")
        if not results:
            raise TrueLayerBadResponse("TrueLayer /me returned no connection metadata.")
        return results[0]

    async def accounts(self) -> list[TrueLayerAccount]:
        """List the connection's bank accounts."""
        return await self._get(ACCOUNTS_URL, TrueLayerAccount, "/accounts")

    async def balance(self, account_id: str) -> TrueLayerBalance:
        """Fetch one account's balance; raise TrueLayerBadResponse if none comes back."""
        results = await self._get(
            f"{ACCOUNTS_URL}/{account_id}/balance", TrueLayerBalance, "/accounts/{id}/balance"
        )
        if not results:
            raise TrueLayerBadResponse("TrueLayer returned no balance for an account.")
        return results[0]

    async def transactions(
        self, account_id: str, since: datetime, until: datetime
    ) -> list[TrueLayerTransaction]:
        """Booked transactions between two times."""
        return await self._get(
            f"{ACCOUNTS_URL}/{account_id}/transactions",
            TrueLayerTransaction,
            "/accounts/{id}/transactions",
            params={"from": since.isoformat(), "to": until.isoformat()},
        )

    async def pending_transactions(self, account_id: str) -> list[TrueLayerTransaction]:
        """Pending transactions. Empty when the bank doesn't report them (HTTP 501)."""
        try:
            return await self._get(
                f"{ACCOUNTS_URL}/{account_id}/transactions/pending",
                TrueLayerTransaction,
                "/accounts/{id}/transactions/pending",
            )
        except TrueLayerUnavailable as exc:
            if exc.status_code == HTTPStatus.NOT_IMPLEMENTED:
                return []
            raise

    async def _get[T](
        self, url: str, item: type[T], action: str, params: dict[str, str] | None = None
    ) -> list[T]:
        """GET a Data API endpoint and return its `results` list as `item` models."""
        body = await request_json(
            self._http,
            "GET",
            url,
            schema=DataResults[item],
            action=action,
            headers=self._headers,
            params=params,
            read_error=_error_code,
        )
        return body.results


def _error_code(response: httpx.Response) -> str | None:
    """TrueLayer's error code from a failed response, e.g. "sca_exceeded"."""
    try:
        error = response.json().get("error")
    except (ValueError, AttributeError):
        return None
    return error if isinstance(error, str) else None
