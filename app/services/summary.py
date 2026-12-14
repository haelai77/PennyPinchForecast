"""Monthly summary: balances plus money in, money out and spending by category, per currency.

Amounts in different currencies are never added together. Pending transactions count towards
the month: they are money already spent, even if the bank hasn't booked it yet.
"""

from collections import defaultdict
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AccountKind
from app.repositories import accounts as accounts_repo
from app.repositories import transactions as transactions_repo
from app.schemas.summary import CategoryTotal, CurrencySummary, MonthSummary


def month_bounds(month: date) -> tuple[datetime, datetime]:
    """[first instant of the month, first instant of the next) in UTC."""
    start = datetime(month.year, month.month, 1, tzinfo=UTC)
    end = datetime(month.year + month.month // 12, month.month % 12 + 1, 1, tzinfo=UTC)
    return start, end


async def monthly_summary(session: AsyncSession, month: date) -> MonthSummary:
    """Summarise a month per currency: balances, investments, money in/out, spending by category."""
    since, until = month_bounds(month)

    balances: dict[str, Decimal] = defaultdict(Decimal)
    investments: dict[str, Decimal] = defaultdict(Decimal)
    for row in await accounts_repo.list_accounts(session):
        if row.balance is not None:
            bucket = investments if row.account.kind == AccountKind.INVESTMENT else balances
            bucket[row.balance.currency] += row.balance.current

    totals = {
        currency: (money_in, money_out)
        for currency, money_in, money_out in await transactions_repo.month_totals(
            session, since, until
        )
    }
    categories: dict[str, list[CategoryTotal]] = defaultdict(list)
    for currency, category, total, count in await transactions_repo.spending_by_category(
        session, since, until
    ):
        categories[currency].append(CategoryTotal(category=category, total=total, count=count))

    summaries = []
    for currency in sorted(balances.keys() | investments.keys() | totals.keys()):
        money_in, money_out = totals.get(currency, (Decimal(0), Decimal(0)))
        summaries.append(
            CurrencySummary(
                currency=currency,
                balance=balances.get(currency, Decimal(0)),
                investments=investments.get(currency, Decimal(0)),
                money_in=money_in,
                money_out=money_out,
                net=money_in + money_out,
                spending_by_category=categories.get(currency, []),
            )
        )
    return MonthSummary(month=f"{month:%Y-%m}", currencies=summaries)
