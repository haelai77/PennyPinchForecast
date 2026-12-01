"""TrueLayer Data API calls, made with a user's access token."""

from typing import Any

import httpx
from pydantic import ValidationError

from app.integrations.truelayer.errors import (
    TrueLayerBadResponse,
    TrueLayerRejected,
    TrueLayerUnavailable,
)
from app.integrations.truelayer.http import new_client
from app.integrations.truelayer.schemas import ConnectionMetadata

DATA_API_URL = "https://api.truelayer.com/data/v1"
ME_URL = f"{DATA_API_URL}/me"


async def get_connection_metadata(access_token: str) -> ConnectionMetadata:
    """Identify which bank a token belongs to and when its consent expires."""
    results = await _get_results("/me", access_token)
    if not results:
        raise TrueLayerBadResponse("TrueLayer /me returned no connection metadata.")
    try:
        return ConnectionMetadata.model_validate(results[0])
    except ValidationError as exc:
        raise TrueLayerBadResponse("Unexpected TrueLayer /me response.") from exc


async def _get_results(path: str, access_token: str) -> list[dict[str, Any]]:
    """GET a Data API endpoint and return its `results` list."""
    try:
        async with new_client() as client:
            response = await client.get(
                f"{DATA_API_URL}{path}", headers={"Authorization": f"Bearer {access_token}"}
            )
    except httpx.RequestError as exc:
        raise TrueLayerUnavailable(f"Could not reach TrueLayer {path}.") from exc

    if response.is_server_error:
        raise TrueLayerUnavailable(f"TrueLayer {path} failed: HTTP {response.status_code}.")
    if not response.is_success:
        raise TrueLayerRejected(response.status_code)

    try:
        body = response.json()
    except ValueError as exc:
        raise TrueLayerBadResponse(f"TrueLayer {path} returned invalid JSON.") from exc
    results = body.get("results") if isinstance(body, dict) else None
    if not isinstance(results, list):
        raise TrueLayerBadResponse(f"TrueLayer {path} response has no results list.")
    return results
