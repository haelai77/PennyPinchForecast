"""Statement uploads: a small page to pick a file, and the endpoint that imports it.

Chase UK isn't available through TrueLayer for reading data, so its transactions arrive as PDF
or CSV statements exported from the Chase app.
"""

from dataclasses import asdict
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from fastapi.responses import HTMLResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.integrations.chase import StatementParseError, parse_csv, parse_pdf
from app.schemas.imports import ImportOut
from app.services.imports import import_chase_statement

router = APIRouter(tags=["Imports"])

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
UPLOAD_PAGE = Path(__file__).with_name("upload_page.html")


@router.get("/imports", response_class=HTMLResponse)
async def upload_page() -> str:
    """A page for uploading a Chase statement from a phone or laptop."""
    return UPLOAD_PAGE.read_text()


@router.post("/imports/chase")
async def import_chase(
    file: UploadFile,
    session: Annotated[AsyncSession, Depends(get_session)],
    account_name: Annotated[str | None, Form(max_length=100)] = None,
) -> ImportOut:
    """Import a Chase PDF or CSV statement. CSVs need `account_name` (the account's app name)."""
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "Statements must be under 10 MB.")
    try:
        if data.startswith(b"%PDF"):
            statement = parse_pdf(data)
        elif account_name:
            statement = parse_csv(data, account_name.strip())
        else:
            raise HTTPException(422, "For a CSV, give the account's name as it appears in the app.")
    except StatementParseError as exc:
        raise HTTPException(422, str(exc)) from exc
    return ImportOut(**asdict(await import_chase_statement(session, statement)))
