"""Runs the SQL the AI writes, with a login that can only read the `analysis` views.

Postgres is what keeps bank tokens out of reach: the `analyst` login has no rights on the real
tables (scripts/create_analyst.py), so nothing here inspects the SQL. The rest limits the damage of
a bad query: read-only, one statement, five seconds, 1,000 rows, and a connection of its own.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

import psycopg
from sqlalchemy.engine import make_url

MAX_ROWS = 1000
SETUP = "SET search_path = analysis; SET statement_timeout = '5s'"


class QueryError(Exception):
    """Postgres refused or stopped the query. The message is for the AI, so it can fix the SQL."""


@dataclass
class QueryResult:
    """Column names and rows of plain JSON values. `cut` if there were more than MAX_ROWS."""

    columns: list[str]
    rows: list[list[Any]]
    cut: bool


async def run_query(analyst_url: str, sql: str) -> QueryResult:
    """Run one SELECT as the analyst login and return its first MAX_ROWS rows."""
    url = make_url(analyst_url).set(drivername="postgresql").render_as_string(hide_password=False)
    # As a subquery only a SELECT fits, and Postgres stops at the limit instead of sending it all.
    limited = f"SELECT * FROM (\n{sql.strip().rstrip(';')}\n) AS query LIMIT {MAX_ROWS + 1}"
    try:
        async with await psycopg.AsyncConnection.connect(url, connect_timeout=10) as conn:
            await conn.execute(SETUP)
            await conn.commit()
            await conn.set_read_only(True)
            # prepare=True: Postgres refuses more than one statement.
            cursor = await conn.execute(limited, prepare=True)
            rows = await cursor.fetchall()
            columns = [c.name for c in cursor.description or []]
    except psycopg.Error as exc:
        raise QueryError(exc.diag.message_primary or "The database can't be reached.") from exc
    return QueryResult(
        columns, [[_plain(v) for v in row] for row in rows[:MAX_ROWS]], len(rows) > MAX_ROWS
    )


def _plain(value: Any) -> Any:
    """A database value as JSON can hold it."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, date):  # datetimes too
        return value.isoformat()
    return value if isinstance(value, str | int | float | bool | None) else str(value)
