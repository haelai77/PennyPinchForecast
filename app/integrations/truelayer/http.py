"""The one place TrueLayer requests are sent: send, map failures to TrueLayer errors, validate JSON.

Both clients call `request_json`, so every endpoint fails the same way and callers never handle
raw httpx or pydantic errors.
"""

from collections.abc import Callable
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

from app.integrations.truelayer.errors import (
    TrueLayerBadResponse,
    TrueLayerRejected,
    TrueLayerUnavailable,
)

# Reads the error body of a failed response (and may log it); returns its OAuth error code.
ErrorReader = Callable[[httpx.Response], str | None]


async def request_json[M: BaseModel](
    http: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    schema: type[M],
    action: str,
    read_error: ErrorReader | None = None,
    **request: Any,
) -> M:
    """Send one request and return its body validated as `schema`.

    Raises TrueLayerUnavailable (unreachable or 5xx: retry later), TrueLayerRejected (4xx, with
    the error code from `read_error`) or TrueLayerBadResponse (2xx in an unexpected shape).
    """
    try:
        response = await http.request(method, url, **request)
    except httpx.RequestError as exc:
        raise TrueLayerUnavailable(f"Could not reach TrueLayer for {action}.") from exc

    if not response.is_success:
        error = read_error(response) if read_error else None
        if response.is_server_error:
            raise TrueLayerUnavailable(
                f"TrueLayer {action} failed: HTTP {response.status_code}.", response.status_code
            )
        raise TrueLayerRejected(response.status_code, error)

    try:
        return schema.model_validate_json(response.content)
    except ValidationError as exc:  # also covers a body that isn't JSON
        raise TrueLayerBadResponse(f"Unexpected TrueLayer {action} response.") from exc
