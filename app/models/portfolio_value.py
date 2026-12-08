"""The `portfolio_values` table: an investment account's rebuilt value at the end of each day."""

from datetime import date
from decimal import Decimal

from sqlalchemy import BigInteger, Date, ForeignKey, Identity, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Money


class PortfolioValue(Base):
    """One day's value of an investment account in pounds: cash plus holdings at that day's
    prices. Rebuilt from the order history, so a rebuild replaces earlier rows."""

    __tablename__ = "portfolio_values"
    __table_args__ = (UniqueConstraint("account_id", "day"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    day: Mapped[date] = mapped_column(Date)
    value: Mapped[Decimal] = mapped_column(Money)
    cash: Mapped[Decimal] = mapped_column(Money)
