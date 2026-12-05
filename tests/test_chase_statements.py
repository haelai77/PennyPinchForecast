"""The Chase PDF statement parser, and its running-balance check."""

from datetime import date
from decimal import Decimal

import pytest

from app.integrations.chase import StatementParseError, parse_pdf, parse_statement_text
from tests.fake_statements import STATEMENT_LINES, text_pdf

D = Decimal


def test_pdf_statement_is_read_with_its_account_period_and_closing_balance():
    statement = parse_pdf(text_pdf(STATEMENT_LINES))

    assert (statement.account_name, statement.account_number, statement.sort_code) == (
        "Test Pot",
        "12345678",
        "00-00-00",
    )
    assert (statement.period_start, statement.period_end) == (date(2026, 10, 1), date(2026, 10, 31))
    assert statement.closing_balance == D("2587.00")
    assert [(t.kind, t.amount) for t in statement.transactions] == [
        ("Purchase", D("-3.50")),
        ("Purchase", D("-3.50")),
        ("Payment", D("-900.00")),
        ("Direct Debit", D("-6.00")),
        ("Payment", D("2500.00")),  # "+£2,500.00"
    ]


def test_a_misread_row_is_caught_by_the_running_balance():
    lines = [line.replace("-£6.00 £87.00", "-£60.00 £87.00") for line in STATEMENT_LINES]

    with pytest.raises(StatementParseError, match="Balance doesn't add up on 15 Oct 2026"):
        parse_statement_text("\n".join(lines))


@pytest.mark.parametrize("data", [b"not a pdf at all", text_pdf(["Some other bank's letter"])])
def test_files_that_are_not_chase_statements_are_rejected(data):
    with pytest.raises(StatementParseError):
        parse_pdf(data)
