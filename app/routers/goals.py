"""The goals page: what visitors see (public_router), and mine, with ticks and the week as JSON."""

import json
from datetime import date, datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Form, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.access import require_own_site
from app.core.db import get_session
from app.schemas.goals import GoalsOut, Progress, PublicGoalsOut, TickIn
from app.services import goals as service

router = APIRouter(prefix="/goals", tags=["Goals"])
public_router = APIRouter(prefix="/goals", tags=["Public"])


def uk_today() -> date:
    """Today in the UK, wherever the server is (a dependency, so tests can choose the day)."""
    return datetime.now(ZoneInfo("Europe/London")).date()


Session = Annotated[AsyncSession, Depends(get_session)]
Today = Annotated[date, Depends(uk_today)]
NOT_LOADED = HTTPException(404, "No goals are loaded yet.")


@public_router.get("")
async def public_goals(session: Session, today: Today) -> PublicGoalsOut:
    """The visible areas and the rings' totals. A private area is only a name."""
    try:
        return await service.public_goals(session, today)
    except service.NoGoals:
        raise NOT_LOADED from None


@router.get("")
async def my_goals(session: Session, today: Today) -> GoalsOut:
    """Every action, what's ticked, and my progress."""
    try:
        return await service.my_goals(session, today)
    except service.NoGoals:
        raise NOT_LOADED from None


@router.post("/ticks", dependencies=[Depends(require_own_site)])
async def tick(body: Annotated[TickIn, Form()], session: Session, today: Today) -> Progress:
    """Tick or untick an action for today or yesterday; answers with the new progress.

    A form, not JSON: see POST /reveal."""
    try:
        return await service.tick(session, today, body)
    except service.NoGoals:
        raise NOT_LOADED from None
    except service.BadTick as e:
        raise HTTPException(422, str(e)) from e


@router.get("/plan")
async def week_plan(
    session: Session, today: Today, week: Literal["this", "next"] = "next"
) -> Response:
    """A week as JSON, for an AI to plan my calendar from: next week, or the rest of this one."""
    try:
        plan = (await service.load_tracker(session, today)).week_plan(week == "this")
    except service.NoGoals:
        raise NOT_LOADED from None
    name = f"goals-week-{plan['plan_for']['from']}.json"
    return Response(
        json.dumps(jsonable_encoder(plan), indent=2, ensure_ascii=False),
        media_type="application/json; charset=utf-8",
        # inline: the browser shows it; the name is for saving it from there.
        headers={"Content-Disposition": f'inline; filename="{name}"'},
    )
