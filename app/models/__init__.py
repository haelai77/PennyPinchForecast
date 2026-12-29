"""Database models, one module per table.

Importing this package registers every table on Base.metadata, which Alembic relies on.
"""

from app.models.account import Account
from app.models.balance_snapshot import BalanceSnapshot
from app.models.base import Base
from app.models.connection import Connection
from app.models.enums import AccountKind, Provider
from app.models.forecast_cache import ForecastCache
from app.models.goal_plan import GoalPlan
from app.models.goal_tick import GoalTick
from app.models.oauth_attempt import OAuthAttempt
from app.models.portfolio_value import PortfolioValue
from app.models.transaction import Transaction

__all__ = [
    "Account",
    "AccountKind",
    "BalanceSnapshot",
    "Base",
    "Connection",
    "ForecastCache",
    "GoalPlan",
    "GoalTick",
    "OAuthAttempt",
    "PortfolioValue",
    "Provider",
    "Transaction",
]
