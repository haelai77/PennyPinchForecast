"""Trading 212 client: read-only access to your own Invest / Stocks ISA account with an API key.

Import from here; URLs and helpers stay in the submodules.
"""

from app.integrations.trading212.client import Trading212Client
from app.integrations.trading212.errors import (
    Trading212Error,
    Trading212Rejected,
    Trading212Unavailable,
)
from app.integrations.trading212.schemas import (
    AccountSummary,
    CashMovement,
    Dividend,
    Instrument,
    Order,
    Position,
)

__all__ = [
    "AccountSummary",
    "CashMovement",
    "Dividend",
    "Instrument",
    "Order",
    "Position",
    "Trading212Client",
    "Trading212Error",
    "Trading212Rejected",
    "Trading212Unavailable",
]
