"""Read a CSV exported from a Chase UK custom statement.

The exact columns of Chase's CSV haven't been seen yet, so columns are matched by name from the
common options below. An unrecognised file fails with the columns it found, so the mapping is
easy to fix.
"""

import csv
import io
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from app.integrations.chase.errors import StatementParseError
from app.integrations.chase.schemas import Statement, StatementTransaction

# Accepted header names (lower case) for each field.
DATE_COLUMNS = ("date", "transaction date", "posted date", "completed date")
DESCRIPTION_COLUMNS = ("transaction details", "description", "details", "merchant", "name")
AMOUNT_COLUMNS = ("amount", "value")
MONEY_IN_COLUMNS = ("money in", "paid in", "credit")
MONEY_OUT_COLUMNS = ("money out", "paid out", "debit")
BALANCE_COLUMNS = ("balance", "running balance")
TYPE_COLUMNS = ("type", "transaction type")
DATE_FORMATS = ("%d/%m/%Y", "%Y-%m-%d", "%d %b %Y", "%d-%m-%Y")


def parse_csv(data: bytes, account_name: str = "Chase") -> Statement:
    """Read a Chase CSV export from its bytes. Raises StatementParseError."""
    try:
        rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
    except (UnicodeDecodeError, csv.Error) as exc:
        raise StatementParseError("This file isn't a readable CSV.") from exc
    if not rows:
        raise StatementParseError("The CSV has no rows.")

    columns = {name.strip().lower(): name for name in rows[0] if name}
    date_col = _column(columns, DATE_COLUMNS)
    description_col = _column(columns, DESCRIPTION_COLUMNS)
    amount_col = _column(columns, AMOUNT_COLUMNS, required=False)
    in_col = _column(columns, MONEY_IN_COLUMNS, required=False)
    out_col = _column(columns, MONEY_OUT_COLUMNS, required=False)
    balance_col = _column(columns, BALANCE_COLUMNS, required=False)
    type_col = _column(columns, TYPE_COLUMNS, required=False)
    if amount_col is None and not (in_col and out_col):
        raise StatementParseError(f"No amount column found. Columns: {', '.join(columns)}")

    transactions = []
    for row in rows:
        if amount_col:
            amount = _money(row[amount_col])
        else:
            amount = _money(row[in_col] or "0") - _money(row[out_col] or "0")
        transactions.append(
            StatementTransaction(
                day=_day(row[date_col]),
                description=row[description_col].strip(),
                kind=(row[type_col] or "").strip() if type_col else "",
                amount=amount,
                balance=_money(row[balance_col]) if balance_col and row[balance_col] else None,
            )
        )
    transactions.sort(key=lambda t: t.day)  # exports may list newest first
    days = [t.day for t in transactions]
    return Statement(
        account_name=account_name,
        account_number=None,
        sort_code=None,
        period_start=min(days),
        period_end=max(days),
        closing_balance=None,  # row order within a day is uncertain, so no closing balance
        transactions=transactions,
    )


def _column(columns: dict[str, str], options: tuple[str, ...], required: bool = True) -> str | None:
    """The file's header that matches one of `options` (case-insensitive)."""
    for option in options:
        if option in columns:
            return columns[option]
    if required:
        raise StatementParseError(
            f"No {options[0]!r} column found. Columns in the file: {', '.join(columns)}"
        )
    return None


def _money(text: str) -> Decimal:
    """'-£1,234.56', '1234.56' or '(12.00)' → Decimal. Raises StatementParseError."""
    cleaned = text.strip().replace("£", "").replace(",", "").replace("+", "")
    if cleaned.startswith("(") and cleaned.endswith(")"):
        cleaned = "-" + cleaned[1:-1]
    try:
        return Decimal(cleaned)
    except InvalidOperation as exc:
        raise StatementParseError(f"Not an amount: {text!r}") from exc


def _day(text: str) -> date:
    """A date in any of DATE_FORMATS. Raises StatementParseError."""
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            continue
    raise StatementParseError(f"Not a date: {text!r}")
