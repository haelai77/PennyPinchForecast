import logging
from datetime import UTC, datetime, timedelta

import httpx
from pydantic import BaseModel, Field, SecretStr

from app.app_settings import Settings

logger = logging.getLogger(__name__)


# note the naming conventions, pascal case for class names and snake case for function names as of pep 8 
class TrueLayerTokens(BaseModel):
    """TrueLayer tokens and their access-token expiry metadata (deserialised)."""

    access_token: SecretStr = Field(min_length=1)
    refresh_token: SecretStr | None = None
    expires_in: int = Field(gt=0)
    token_type: str
    received_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @property
    def expires_at(self) -> datetime:
        """Return the estimated access-token expiry in UTC."""
        return self.received_at + timedelta(seconds=self.expires_in)


async def exchange_code(code: str, settings: Settings) -> TrueLayerTokens:
    """Exchange a one-time authorisation code for TrueLayer tokens."""
    async with httpx.AsyncClient(timeout=15.0) as client: # timeout of request is 15 seconds
        response = await client.post(
            "https://auth.truelayer.com/connect/token",
            data={
                "grant_type": "authorization_code",
                "client_id": settings.truelayer_client_id,
                "client_secret": settings.truelayer_client_secret.get_secret_value(),
                "redirect_uri": settings.truelayer_redirect_uri,
                "code": code,
            },
        )
        if not response.is_success:
            # Log only OAuth error fields, never the full body or request credentials.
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
                for sensitive in (code, settings.truelayer_client_secret.get_secret_value()):
                    if sensitive:
                        value = value.replace(sensitive, "[REDACTED]")
                # Bound external text and keep each log entry on one line.
                details.append(" ".join(value.split())[:500])

            logger.warning(
                "TrueLayer token exchange failed: HTTP %s; error=%s; description=%s",
                response.status_code,
                *details,
            )

        response.raise_for_status()
        return TrueLayerTokens.model_validate(response.json()) # basemodel parent class for TrueLayerTokens allows for deserialisation as well as validation of responses. 
