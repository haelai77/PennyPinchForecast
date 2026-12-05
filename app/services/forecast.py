"""The balance forecast: the rules baseline run on the total across all accounts in one currency.

Transfers between your own connected accounts cancel out in the total, so the forecast only
follows real income and spending.
"""

from datetime import timedelta
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.forecasting import methods, recurring
from app.forecasting.series import AccountHistory, Txn, total_daily_balances
from app.repositories import accounts as accounts_repo
from app.repositories import transactions as transactions_repo
from app.schemas.forecast import ForecastDay, ForecastOut, ScheduledPayment


class NoForecastData(Exception):
    """There are no synced accounts with transactions and a balance in that currency."""


async def load_account_histories(session: AsyncSession, currency: str) -> list[AccountHistory]:
    """Each account's booked transactions and newest balance, for accounts in `currency`."""
    newest_balance = {
        row.account.id: row.balance
        for row in await accounts_repo.list_accounts(session)
        if row.account.currency == currency and row.balance is not None
    }
    txns: dict[int, list[Txn]] = {account_id: [] for account_id in newest_balance}
    rows = await transactions_repo.booked_for_accounts(session, newest_balance)
    for account_id, booked_at, amount, description, category in rows:
        txns[account_id].append(Txn(booked_at.date(), amount, description, category))
    return [
        AccountHistory(txns[i], balance.current, balance.as_of.date())
        for i, balance in newest_balance.items()
        if txns[i]  # no transactions yet: nothing to rebuild a history from
    ]


async def forecast_total(session: AsyncSession, days: int, currency: str) -> ForecastOut:
    """Forecast the end-of-day total for the next `days` days. Raises NoForecastData."""
    accounts = await load_account_histories(session, currency)
    if not accounts:
        raise NoForecastData(f"No synced {currency} accounts to forecast. Run POST /sync first.")

    balances = total_daily_balances(accounts)
    as_of = max(balances)
    txns = [t for a in accounts for t in a.txns]
    forecast = methods.baseline(txns, balances[as_of], as_of, days)

    points = [
        ForecastDay(day=as_of + timedelta(days=h), balance=balance)
        for h, balance in enumerate(forecast.balances, start=1)
    ]
    end = as_of + timedelta(days=days)
    scheduled = [
        ScheduledPayment(day=day, payee=item.key, amount=item.amount)
        for item in forecast.items
        for day in recurring.occurrences(item, as_of, end)
    ]
    lowest = min(points, key=lambda p: p.balance)
    return ForecastOut(
        currency=currency,
        as_of=as_of,
        starting_balance=balances[as_of],
        everyday_per_day=forecast.everyday_per_day,
        days=points,
        scheduled=sorted(scheduled, key=lambda s: s.day),
        lowest=lowest,
        goes_below_zero=lowest.balance < Decimal(0),
    )
