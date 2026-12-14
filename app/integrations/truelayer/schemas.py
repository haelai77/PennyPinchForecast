"""Pydantic models for TrueLayer responses this app reads."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field, SecretStr, model_validator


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


class TrueLayerAccount(BaseModel):
    """One bank account from GET /data/v1/accounts."""

    account_id: str = Field(min_length=1)
    account_type: str | None = None
    display_name: str
    currency: str = Field(min_length=3, max_length=3)
    provider: TrueLayerProvider | None = None


class TrueLayerBalance(BaseModel):
    """An account balance from GET /data/v1/accounts/{id}/balance."""

    currency: str = Field(min_length=3, max_length=3)
    current: Decimal
    available: Decimal | None = None
    update_timestamp: datetime


class TrueLayerTransaction(BaseModel):
    """A booked or pending transaction. `amount` is signed: negative is money out."""

    transaction_id: str = Field(min_length=1)
    timestamp: datetime
    description: str
    amount: Decimal
    currency: str = Field(min_length=3, max_length=3)
    transaction_type: str | None = None
    transaction_category: str | None = None
    transaction_classification: list[str] = Field(default_factory=list)
    merchant_name: str | None = None
    # The item exactly as TrueLayer sent it, stored for reconciliation and later re-parsing.
    raw: dict[str, Any] = Field(default_factory=dict, exclude=True)

    @model_validator(mode="before")
    @classmethod
    def _keep_raw(cls, data: Any) -> Any:
        """Copy the incoming item into `raw` before parsing, so it is stored unchanged."""
        if isinstance(data, dict):
            return {**data, "raw": dict(data)}
        return data


class DataResults[T](BaseModel):
    """The Data API's envelope: every endpoint wraps its items in a `results` list."""

    results: list[T]
