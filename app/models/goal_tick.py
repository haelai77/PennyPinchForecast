"""The `goal_ticks` table: one row for each thing ticked off."""

from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class GoalTick(Base):
    """An action done in one period. `period` is the first day the tick covers: the day itself, that
    week's Monday, the 1st, or 1 January for something done once. A new period has no row yet, so
    nothing is ever reset. The three keys together stop the same thing being ticked twice."""

    __tablename__ = "goal_ticks"

    year: Mapped[int] = mapped_column(ForeignKey("goal_plans.year"), primary_key=True)
    action: Mapped[str] = mapped_column(Text, primary_key=True)
    period: Mapped[date] = mapped_column(Date, primary_key=True)
    ticked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
