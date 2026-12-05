"""Read a Chase UK PDF statement (the monthly ones, or a custom date range).

The PDFs contain real text. pdfplumber gives one line per transaction followed by a line with
its type:

    01 Nov 2026 Sainsbury's -£3.95 £1,989.77
    Purchase

Every row is checked against the running balance, so a misread line can't slip through.
"""

import io
import re
from datetime import date, datetime
from decimal import Decimal

import pdfplumber

from app.integrations.chase.errors import StatementParseError
from app.integrations.chase.schemas import Statement, StatementTransaction

MONEY = r"[+-]?-?£[\d,]+\.\d{2}"
TRANSACTION = re.compile(rf"^(\d{{2}} \w{{3}} \d{{4}}) (.+) ({MONEY}) ({MONEY})$")
OPENING_OR_CLOSING = re.compile(rf"^\d{{2}} \w{{3}} \d{{4}} (Opening|Closing) balance ({MONEY})$")
TITLE = re.compile(r"^(.+) statement")
ACCOUNT_NUMBER = re.compile(r"Account number: (\d+)")
SORT_CODE = re.compile(r"Sort code: ([\d-]+)")
PERIOD = re.compile(r"^(\d{2} \w+ \d{4}) - (\d{2} \w+ \d{4})$")


def parse_pdf(data: bytes) -> Statement:
    """Read a Chase PDF statement from its bytes. Raises StatementParseError."""
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    except Exception as exc:  # pdfplumber raises several types for non-PDF input
        raise StatementParseError("This file isn't a readable PDF.") from exc
    return parse_statement_text(text)


def parse_statement_text(text: str) -> Statement:
    """Read the text of a Chase statement (as extracted from the PDF)."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    transactions: list[StatementTransaction] = []
    opening = closing = None

    for i, line in enumerate(lines):
        if match := OPENING_OR_CLOSING.match(line):
            if match.group(1) == "Opening":
                opening = opening if opening is not None else _money(match.group(2))
            else:
                closing = _money(match.group(2))
        elif match := TRANSACTION.match(line):
            day, description, amount, balance = match.groups()
            kind = lines[i + 1] if i + 1 < len(lines) else ""
            transactions.append(
                StatementTransaction(
                    day=_day(day),
                    description=description,
                    kind=kind,
                    amount=_money(amount),
                    balance=_money(balance),
                )
            )

    if not transactions and opening is None:
        raise StatementParseError("No Chase transactions found. Is this a Chase UK statement?")
    _check_running_balance(opening, transactions, closing)
    start, end = _period(lines)
    return Statement(
        account_name=_first(TITLE, lines) or "Chase",
        account_number=_first(ACCOUNT_NUMBER, lines),
        sort_code=_first(SORT_CODE, lines),
        period_start=start,
        period_end=end,
        closing_balance=closing,
        transactions=transactions,
    )


def _check_running_balance(
    opening: Decimal | None, transactions: list[StatementTransaction], closing: Decimal | None
) -> None:
    """Each row's balance must equal the previous balance plus its amount, ending at closing."""
    balance = opening
    for t in transactions:
        if balance is not None and balance + t.amount != t.balance:
            raise StatementParseError(
                f"Balance doesn't add up on {t.day:%d %b %Y} ({t.description}): the layout may "
                "have changed."
            )
        balance = t.balance
    if closing is not None and balance is not None and balance != closing:
        raise StatementParseError("Transactions don't add up to the closing balance.")


def _money(text: str) -> Decimal:
    """'-£1,234.56' or '+£3.00' → Decimal('-1234.56') / Decimal('3.00')."""
    negative = "-" in text
    value = Decimal(text.replace("+", "").replace("-", "").replace("£", "").replace(",", ""))
    return -value if negative else value


def _day(text: str) -> date:
    """'01 Nov 2026' → date(2026, 11, 1)."""
    return datetime.strptime(text, "%d %b %Y").date()


def _first(pattern: re.Pattern[str], lines: list[str]) -> str | None:
    """The first capture of `pattern` in any line, or None."""
    for line in lines:
        if match := pattern.search(line):
            return match.group(1).strip()
    return None


def _period(lines: list[str]) -> tuple[date | None, date | None]:
    """The statement's date range, from a line like '01 November 2026 - 30 November 2026'."""
    for line in lines:
        if match := PERIOD.match(line):
            start, end = (datetime.strptime(d, "%d %B %Y").date() for d in match.groups())
            return start, end
    return None, None
