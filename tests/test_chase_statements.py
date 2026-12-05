"""Chase statement parsers: the PDF layout (with its running-balance check) and CSV exports."""

from datetime import date
from decimal import Decimal

import pytest

from app.integrations.chase import StatementParseError, parse_csv, parse_pdf, parse_statement_text
from tests.fake_statements import CSV_WITH_AMOUNT, STATEMENT_LINES, text_pdf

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


def test_csv_with_one_amount_column_is_read_oldest_first():
    statement = parse_csv(CSV_WITH_AMOUNT, "Test Pot")

    assert [t.day for t in statement.transactions] == [date(2026, 10, 1)] * 2 + [date(2026, 10, 2)]
    assert statement.transactions[-1].amount == D("-900.00")
    assert statement.transactions[-1].balance == D("93.00")


def test_csv_with_money_in_and_money_out_columns():
    data = b"Date,Description,Money in,Money out\n2026-10-28,From Employer,2500.00,\n"

    [t] = parse_csv(data, "Test Pot").transactions

    assert t.amount == D("2500.00")


def test_an_unrecognised_csv_says_which_columns_it_found():
    with pytest.raises(StatementParseError, match="Columns in the file: when, what, how much"):
        parse_csv(b"When,What,How much\n1,2,3\n", "Test Pot")
