"""TrueLayer auth server client: the authorisation link, code exchange and token refresh.

Built once at startup with the app's credentials. It only talks to TrueLayer; storing tokens and
deciding when to refresh is the services' job.
"""

import logging
from urllib.parse import urlencode

import httpx

from app.integrations.truelayer.http import request_json
from app.integrations.truelayer.schemas import TrueLayerTokens

logger = logging.getLogger(__name__)

AUTH_URL = "https://auth.truelayer.com/"
TOKEN_URL = "https://auth.truelayer.com/connect/token"
# offline_access is what makes TrueLayer issue a refresh token.
SCOPES = "accounts balance transactions offline_access"


class TrueLayerAuthClient:
    """Calls TrueLayer's auth server with this app's client credentials."""

    def __init__(
        self, http: httpx.AsyncClient, client_id: str, client_secret: str, redirect_uri: str
    ) -> None:
        """Share the app's HTTP client and keep the app's TrueLayer credentials."""
        self._http = http
        self.client_id = client_id
        self._client_secret = client_secret
        self.redirect_uri = redirect_uri

    @property
    def has_client_secret(self) -> bool:
        """Whether a client secret is configured (blank does not count)."""
        return bool(self._client_secret.strip())

    def authorize_url(self, state: str, provider_id: str | None = None) -> str:
        """The TrueLayer page where the user picks a bank and approves access.

        With `provider_id` (e.g. "ob-chase") the bank picker is skipped and that bank's consent
        page opens directly. Some banks, Chase UK among them, work this way but aren't listed in
        the picker.
        """
        params = {
            "response_type": "code",
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "scope": SCOPES,
            "state": state,
        }
        if provider_id:
            # TrueLayer requires a provider group that includes the chosen bank.
            params |= {"providers": "uk-ob-all", "provider_id": provider_id}
        return f"{AUTH_URL}?{urlencode(params)}"

    async def exchange_code(self, code: str) -> TrueLayerTokens:
        """Exchange a one-time authorisation code for tokens."""
        return await self._request_tokens(
            {
                "grant_type": "authorization_code",
                "redirect_uri": self.redirect_uri,
                "code": code,
            },
            sensitive=code,
            action="token exchange",
        )

    async def refresh(self, refresh_token: str) -> TrueLayerTokens:
        """Get a new access token without asking the user to re-approve at their bank."""
        return await self._request_tokens(
            {"grant_type": "refresh_token", "refresh_token": refresh_token},
            sensitive=refresh_token,
            action="token refresh",
        )

    async def _request_tokens(
        self, form: dict[str, str], *, sensitive: str, action: str
    ) -> TrueLayerTokens:
        """POST to the token endpoint and parse the tokens, keeping secrets out of error logs."""
        secrets = (sensitive, self._client_secret)
        return await request_json(
            self._http,
            "POST",
            TOKEN_URL,
            schema=TrueLayerTokens,
            action=action,
            read_error=lambda response: _log_oauth_error(response, action, secrets=secrets),
            data={**form, "client_id": self.client_id, "client_secret": self._client_secret},
        )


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
