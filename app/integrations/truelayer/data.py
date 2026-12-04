"""TrueLayer Data API client, bound to one connection's access token.

Cheap to create: make one per use with a token from `get_valid_access_token()`. It never
refreshes tokens itself, because refreshing needs the connection's database lock.
"""

import httpx

from app.integrations.truelayer.errors import TrueLayerBadResponse
from app.integrations.truelayer.http import request_json
from app.integrations.truelayer.schemas import ConnectionMetadata, DataResults

DATA_API_URL = "https://api.truelayer.com/data/v1"
ME_URL = f"{DATA_API_URL}/me"


class TrueLayerDataClient:
    """Reads bank data for one connection."""

    def __init__(self, http: httpx.AsyncClient, access_token: str) -> None:
        self._http = http
        self._headers = {"Authorization": f"Bearer {access_token}"}

    async def me(self) -> ConnectionMetadata:
        """Which bank the token belongs to and when its consent expires."""
        body = await self._get(ME_URL, DataResults[ConnectionMetadata], "/me")
        if not body.results:
            raise TrueLayerBadResponse("TrueLayer /me returned no connection metadata.")
        return body.results[0]

    async def _get[M: DataResults](self, url: str, schema: type[M], action: str) -> M:
        return await request_json(
            self._http, "GET", url, schema=schema, action=action, headers=self._headers
        )
