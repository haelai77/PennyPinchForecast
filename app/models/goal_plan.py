"""The `goal_plans` table: a year's goals, as loaded by scripts/load_goals.py."""

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Integer, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class GoalPlan(Base):
    """One year's goals. `plan` has the shape of app/schemas/goals.py's Plan."""

    __tablename__ = "goal_plans"

    year: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    plan: Mapped[dict[str, Any]] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
