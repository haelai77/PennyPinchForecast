"""What a parsed Chase statement contains. Amounts are signed: negative is money out."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class StatementTransaction:
    day: date
    description: str  # e.g. "Sainsbury's" or "To Countrywide residential letting LTD - 29027"
    kind: str  # Chase's label: "Purchase", "Payment", "Direct Debit", …
    amount: Decimal
    balance: Decimal | None  # running balance after this transaction, when the file has it


@dataclass(frozen=True)
class Statement:
    account_name: str  # the account's name in the app, e.g. "Gold Mines"
    account_number: str | None
    sort_code: str | None
    period_start: date | None
    period_end: date | None
    closing_balance: Decimal | None
    transactions: list[StatementTransaction]
