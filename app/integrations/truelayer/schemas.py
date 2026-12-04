"""Pydantic models for TrueLayer responses this app reads."""

from datetime import UTC, datetime, timedelta

from pydantic import BaseModel, Field, SecretStr


# note the naming conventions: PascalCase for class names and snake_case for function names,
# as of PEP 8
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


class TrueLayerProvider(BaseModel):
    """The bank behind a connection, as named by TrueLayer."""

    provider_id: str = Field(min_length=1)
    display_name: str | None = None


class ConnectionMetadata(BaseModel):
    """The parts of GET /data/v1/me this app uses."""

    provider: TrueLayerProvider
    consent_expires_at: datetime | None = None


class DataResults[T](BaseModel):
    """The Data API's envelope: every endpoint wraps its items in a `results` list."""

    results: list[T]
