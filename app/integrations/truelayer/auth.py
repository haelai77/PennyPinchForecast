"""TrueLayer auth server calls: the authorisation link, code exchange and token refresh."""

import logging
from urllib.parse import urlencode

import httpx

from app.core.config import Settings
from app.integrations.truelayer.errors import (
    TrueLayerBadResponse,
    TrueLayerRejected,
    TrueLayerUnavailable,
)
from app.integrations.truelayer.http import new_client
from app.integrations.truelayer.schemas import TrueLayerTokens

logger = logging.getLogger(__name__)

AUTH_URL = "https://auth.truelayer.com/"
TOKEN_URL = "https://auth.truelayer.com/connect/token"
# offline_access is what makes TrueLayer issue a refresh token.
SCOPES = "accounts balance transactions offline_access"


def build_authorize_url(state: str, settings: Settings) -> str:
    """The TrueLayer page where the user picks a bank and approves access."""
    query = urlencode(
        {
            "response_type": "code",
            "client_id": settings.truelayer_client_id,
            "redirect_uri": settings.truelayer_redirect_uri,
            "scope": SCOPES,
            "state": state,
        }
    )
    return f"{AUTH_URL}?{query}"


async def exchange_code(code: str, settings: Settings) -> TrueLayerTokens:
    """Exchange a one-time authorisation code for TrueLayer tokens."""
    return await _request_tokens(
        {
            "grant_type": "authorization_code",
            "redirect_uri": settings.truelayer_redirect_uri,
            "code": code,
        },
        settings,
        sensitive=(code,),
        action="token exchange",
    )


async def refresh_tokens(refresh_token: str, settings: Settings) -> TrueLayerTokens:
    """Get a new access token without asking the user to re-approve at their bank."""
    return await _request_tokens(
        {"grant_type": "refresh_token", "refresh_token": refresh_token},
        settings,
        sensitive=(refresh_token,),
        action="token refresh",
    )


async def _request_tokens(
    form: dict[str, str], settings: Settings, *, sensitive: tuple[str, ...], action: str
) -> TrueLayerTokens:
    """POST to the token endpoint with app credentials and translate failures."""
    client_secret = settings.truelayer_client_secret.get_secret_value()
    try:
        async with new_client() as client:
            response = await client.post(
                TOKEN_URL,
                data={
                    **form,
                    "client_id": settings.truelayer_client_id,
                    "client_secret": client_secret,
                },
            )
    except httpx.RequestError as exc:
        raise TrueLayerUnavailable(f"Could not reach TrueLayer for {action}.") from exc

    if not response.is_success:
        error = _log_oauth_error(response, action, secrets=(*sensitive, client_secret))
        if response.is_server_error:
            raise TrueLayerUnavailable(f"TrueLayer {action} failed: HTTP {response.status_code}.")
        raise TrueLayerRejected(response.status_code, error)

    try:
        # BaseModel gives TrueLayerTokens deserialisation and validation of the response.
        return TrueLayerTokens.model_validate(response.json())
    except ValueError as exc:  # invalid JSON or pydantic ValidationError
        raise TrueLayerBadResponse(f"Unexpected TrueLayer {action} response.") from exc


def _log_oauth_error(
    response: httpx.Response, action: str, *, secrets: tuple[str, ...]
) -> str | None:
    """Log only the OAuth error fields, redacted and on one line. Returns the error code."""
    try:
        payload = response.json()
    except ValueError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}

    details = []
    for field in ("error", "error_description"):
        value = payload.get(field)
        if not isinstance(value, str):
            value = "not provided"
        for secret in secrets:
            if secret:
                value = value.replace(secret, "[REDACTED]")
        # Bound external text and keep each log entry on one line.
        details.append(" ".join(value.split())[:500])

    logger.warning(
        "TrueLayer %s failed: HTTP %s; error=%s; description=%s",
        action,
        response.status_code,
        *details,
    )
    error = payload.get("error")
    return error if isinstance(error, str) else None
