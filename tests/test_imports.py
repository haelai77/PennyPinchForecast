"""Uploading Chase statements: rows land in the same tables as synced banks, without duplicates."""

import pytest
from sqlalchemy import func, select

from app.models import BalanceSnapshot, Connection, Transaction
from tests.fake_statements import CSV_WITH_AMOUNT, STATEMENT_LINES, text_pdf

pytestmark = pytest.mark.anyio

PDF = text_pdf(STATEMENT_LINES)


async def upload(client, data: bytes, filename: str, account_name: str | None = None):
    """POST a statement file to /imports/chase."""
    form = {"account_name": account_name} if account_name else {}
    return await client.post("/imports/chase", files={"file": (filename, data)}, data=form)


async def count(session, model) -> int:
    """Rows in a table."""
    return await session.scalar(select(func.count()).select_from(model)) or 0


async def test_a_pdf_statement_is_imported_with_its_closing_balance(client, session):
    response = await upload(client, PDF, "statement.pdf")

    assert response.status_code == 200
    body = response.json()
    assert (body["account_name"], body["transactions"], body["balance_recorded"]) == (
        "Test Pot",
        5,
        True,
    )
    assert await count(session, Transaction) == 5
    balance = await session.scalar(select(BalanceSnapshot.current))
    assert str(balance) == "2587.0000"


async def test_uploading_overlapping_statements_does_not_duplicate(client, session):
    await upload(client, PDF, "statement.pdf")
    await upload(client, PDF, "statement.pdf")
    # The CSV repeats three of the PDF's rows (same day, amount, payee and balance).
    await upload(client, CSV_WITH_AMOUNT, "export.csv", account_name="Test Pot")

    assert await count(session, Transaction) == 5


async def test_imported_accounts_are_skipped_by_bank_sync(client, session):
    await upload(client, PDF, "statement.pdf")

    response = await client.post("/sync")

    assert response.json() == []  # nothing to sync: the import connection has no tokens
    assert (await session.scalar(select(Connection.provider))) == "statement_import"


@pytest.mark.parametrize(
    ("data", "filename", "account_name", "message"),
    [
        (CSV_WITH_AMOUNT, "export.csv", None, "account's name"),
        (b"%PDF-1.4 broken", "broken.pdf", None, "readable PDF"),
        (b"When,What\n1,2\n", "other.csv", "Test Pot", "Columns in the file"),
    ],
    ids=["csv-without-account-name", "broken-pdf", "unknown-csv"],
)
async def test_bad_uploads_explain_what_is_wrong(client, data, filename, account_name, message):
    response = await upload(client, data, filename, account_name)

    assert response.status_code == 422
    assert message in response.json()["detail"]


async def test_the_upload_page_is_served(client):
    response = await client.get("/imports")

    assert response.status_code == 200
    assert "Upload a Chase statement" in response.text
