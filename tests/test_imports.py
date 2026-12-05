"""Uploading Chase statements: rows land in the same tables as synced banks, without duplicates."""

import pytest
from sqlalchemy import func, select

from app.models import BalanceSnapshot, Connection, Transaction
from tests.fake_statements import STATEMENT_LINES, text_pdf

pytestmark = pytest.mark.anyio

PDF = text_pdf(STATEMENT_LINES)


async def upload(client, data: bytes, filename: str = "statement.pdf"):
    """POST a statement file to /imports/chase."""
    return await client.post("/imports/chase", files={"file": (filename, data)})


async def count(session, model) -> int:
    """Rows in a table."""
    return await session.scalar(select(func.count()).select_from(model)) or 0


async def test_a_pdf_statement_is_imported_with_its_closing_balance(client, session):
    response = await upload(client, PDF)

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
    await upload(client, PDF)
    # A custom-range statement repeating the first three rows (same day, payee and balance).
    overlap = text_pdf(STATEMENT_LINES[:11] + ["02 Oct 2026 Closing balance £93.00"])
    assert (await upload(client, overlap)).json()["transactions"] == 3

    assert await count(session, Transaction) == 5


async def test_imported_accounts_are_skipped_by_bank_sync(client, session):
    await upload(client, PDF)

    response = await client.post("/sync")

    assert response.json() == []  # nothing to sync: the import connection has no tokens
    assert (await session.scalar(select(Connection.provider))) == "statement_import"


@pytest.mark.parametrize(
    ("data", "message"),
    [(b"%PDF-1.4 broken", "readable PDF"), (b"Date,Amount\n1,2\n", "readable PDF")],
    ids=["broken-pdf", "not-a-pdf"],
)
async def test_bad_uploads_explain_what_is_wrong(client, data, message):
    response = await upload(client, data)

    assert response.status_code == 422
    assert message in response.json()["detail"]


async def test_the_upload_page_is_served(client):
    response = await client.get("/imports")

    assert response.status_code == 200
    assert "Upload a Chase statement" in response.text
