"""Response model for GET /public/preview: what logged-out visitors may see.

Shapes, shares, counts and timing only. No amount, balance, payee, description, account name or
date leaves through here, so the page can draw every chart with stand-in numbers.
"""

from datetime import datetime

from pydantic import BaseModel

from app.schemas.forecast import ForecastPreviewOut


class AccountPreview(BaseModel):
    """One account: its bank and type, and its whole-percent share of the total."""

    bank: str
    kind: str  # "account" or "investment"
    account_type: str | None  # e.g. TRANSACTION, SAVINGS
    share: int  # 0-100


class PaymentPreview(BaseModel):
    """One recurring payment the forecast expects, without its payee or amount."""

    x: int  # days after the forecast starts
    incoming: bool
    big: bool  # at least a tenth of the largest payment: named on the chart, not grouped
    account: int | None  # index into `accounts`


class PreviewOut(BaseModel):
    """Everything the logged-out page draws."""

    forecast: ForecastPreviewOut | None  # None before the first sync
    accounts: list[AccountPreview]
    payments: list[PaymentPreview]
    transaction_count: int
    synced_at: datetime | None
