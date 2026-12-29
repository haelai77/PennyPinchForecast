"""Reads and writes for `goal_plans` and `goal_ticks`."""

from collections import defaultdict
from datetime import date
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import GoalPlan, GoalTick


async def newest_plan(session: AsyncSession) -> GoalPlan | None:
    """The latest year's goals, or None before any are loaded."""
    return await session.scalar(select(GoalPlan).order_by(GoalPlan.year.desc()).limit(1))


async def save_plan(session: AsyncSession, year: int, plan: dict[str, Any]) -> None:
    """Store a year's goals, replacing what was there. Its ticks are kept."""
    stmt = insert(GoalPlan).values(year=year, plan=plan)
    await session.execute(
        stmt.on_conflict_do_update(
            index_elements=[GoalPlan.year], set_={"plan": plan, "updated_at": func.now()}
        )
    )


async def list_ticks(session: AsyncSession, year: int) -> dict[str, set[date]]:
    """The periods each action was ticked in."""
    rows = await session.execute(
        select(GoalTick.action, GoalTick.period).where(GoalTick.year == year)
    )
    ticks: dict[str, set[date]] = defaultdict(set)
    for action, period in rows:
        ticks[action].add(period)
    return ticks


async def set_tick(session: AsyncSession, year: int, action: str, period: date, done: bool) -> None:
    """Tick an action for a period, or take the tick away. Doing either twice changes nothing."""
    if done:
        stmt = insert(GoalTick).values(year=year, action=action, period=period)
        await session.execute(stmt.on_conflict_do_nothing())
        return
    await session.execute(
        delete(GoalTick).where(
            GoalTick.year == year, GoalTick.action == action, GoalTick.period == period
        )
    )
