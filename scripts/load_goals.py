"""Load a year's goals from a file into the database.

    uv run python -m scripts.load_goals data/goals-2027.json

The file is private, so it stays out of Git (`data/` is ignored); its shape is Plan in
app/schemas/goals.py, with a `year`. Loading it again replaces the year's goals and keeps the ticks
of every action whose `id` is unchanged. It writes to DATABASE_URL.
"""

import asyncio
import json
import sys
from pathlib import Path

from app.core.config import get_settings
from app.core.db import dispose_engine, get_sessionmaker
from app.schemas.goals import Plan
from app.services.goals import save_plan


def read_plan(path: Path) -> tuple[int, Plan]:
    """The year and goals in a file. Raises if anything in it is wrong."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if "year" not in raw:
        raise ValueError("The file needs a year.")
    return int(raw.pop("year")), Plan.model_validate(raw)


async def _save(year: int, plan: Plan) -> None:
    async with get_sessionmaker()() as session:
        await save_plan(session, year, plan)
    await dispose_engine()


if __name__ == "__main__":
    try:
        year, plan = read_plan(Path(sys.argv[1]))
    except ValueError as e:  # not JSON, or not a plan (pydantic's error is one too)
        sys.exit(f"Nothing was loaded. {e}")
    asyncio.run(_save(year, plan))
    host = get_settings().database_url.get_secret_value().split("@")[-1].split("/")[0]
    shown = sum(a.visible for a in plan.areas)
    print(f"Loaded {year}: {len(plan.areas)} areas, {shown} visible to visitors, into {host}.")
