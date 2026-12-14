"""The balance forecast: the rules baseline run on the total across all accounts in one currency,
and next to it Chronos-2 (a pretrained model) when its model file is installed.

Transfers between your own connected accounts cancel out in the total, so the forecast only
follows real income and spending. Investment accounts (Trading 212) count as the money moved into
them, not their market value, so share prices don't move a cash forecast.

Computing it takes a second or two (most of it is replaying past forecasts for the range), so
results are cached until the next sync changes the data.
"""

from datetime import timedelta
from decimal import Decimal
from functools import lru_cache

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.forecasting import methods, recurring
from app.forecasting.chronos import Chronos2
from app.forecasting.series import AccountHistory, Txn, total_daily_balances
from app.models import AccountKind
from app.repositories import accounts as accounts_repo
from app.repositories import connections as connections_repo
from app.repositories import forecast_cache as forecast_cache_repo
from app.repositories import transactions as transactions_repo
from app.schemas.forecast import (
    ForecastDay,
    ForecastOut,
    ForecastPreviewOut,
    PreviewLine,
    ScheduledPayment,
)

DEFAULT_DAYS = 30
DEFAULT_CURRENCY = "GBP"


class NoForecastData(Exception):
    """There are no synced accounts with transactions and a balance in that currency."""


async def load_account_histories(session: AsyncSession, currency: str) -> list[AccountHistory]:
    """Each account's booked transactions and newest balance, for accounts in `currency`."""
    accounts = [
        row
        for row in await accounts_repo.list_accounts(session)
        if row.account.currency == currency and row.balance is not None
    ]
    txns: dict[int, list[Txn]] = {row.account.id: [] for row in accounts}
    for (
        account_id,
        booked_at,
        amount,
        description,
        category,
    ) in await transactions_repo.booked_for_accounts(session, txns):
        txns[account_id].append(Txn(booked_at.date(), amount, description, category))

    histories = []
    for row in accounts:
        history = txns[row.account.id]
        if not history:
            continue  # no transactions yet: nothing to rebuild a history from
        if row.account.kind == AccountKind.INVESTMENT:
            # What was moved there (money in minus money out), not its market value.
            balance = sum((t.amount for t in history), Decimal(0))
        else:
            balance = row.balance.current
        histories.append(AccountHistory(history, balance, row.balance.as_of.date()))
    return histories


async def forecast_total(session: AsyncSession, days: int, currency: str) -> ForecastOut:
    """Forecast the end-of-day total for the next `days` days. Raises NoForecastData."""
    accounts = await load_account_histories(session, currency)
    if not accounts:
        raise NoForecastData(f"No synced {currency} accounts to forecast. Run POST /sync first.")

    balances = total_daily_balances(accounts)
    as_of = max(balances)
    txns = [t for a in accounts for t in a.txns]
    forecast = methods.baseline(txns, balances[as_of], as_of, days)
    band = methods.error_band(txns, balances, as_of, days)

    points = []
    for h, balance in enumerate(forecast.balances, start=1):
        low = high = None
        if band:
            low, high = _pence(balance + band[0][h - 1]), _pence(balance + band[1][h - 1])
        day = as_of + timedelta(days=h)
        points.append(ForecastDay(day=day, balance=_pence(balance), low=low, high=high))
    end = as_of + timedelta(days=days)
    scheduled = [
        ScheduledPayment(day=day, payee=item.key, amount=item.amount)
        for item in forecast.items
        for day in recurring.occurrences(item, as_of, end)
    ]
    lowest = min(points, key=lambda p: p.balance)
    model = _chronos()
    chronos = None
    if model is not None:
        predicted = model.forecast(txns, balances, forecast, as_of, days)
        chronos = [
            ForecastDay(day=as_of + timedelta(days=h), balance=balance, low=low, high=high)
            for h, (balance, low, high) in enumerate(
                zip(predicted.median, predicted.low, predicted.high, strict=True), start=1
            )
        ]
    return ForecastOut(
        currency=currency,
        as_of=as_of,
        starting_balance=balances[as_of],
        everyday_per_day=_pence(forecast.everyday_per_day),
        days=points,
        scheduled=sorted(scheduled, key=lambda s: s.day),
        lowest=lowest,
        goes_below_zero=lowest.balance < Decimal(0),
        chronos=chronos,
    )


def to_preview(forecast: ForecastOut) -> ForecastPreviewOut:
    """The forecast's shape without its amounts: every value moved onto one shared 0–1 scale."""
    lines = [forecast.days] + ([forecast.chronos] if forecast.chronos else [])
    values = [forecast.starting_balance] + [
        v for line in lines for p in line for v in (p.balance, p.low, p.high) if v is not None
    ]
    bottom = min(values)
    span = (max(values) - bottom) or Decimal(1)  # a flat forecast sits at 0

    def scale(value: Decimal | None) -> float | None:
        """Where `value` sits between the chart's lowest (0) and highest (1) value."""
        return None if value is None else round(float((value - bottom) / span), 3)

    def preview(points: list[ForecastDay]) -> PreviewLine:
        """One forecast line, with its range, on the shared scale."""
        return PreviewLine(
            balance=[scale(p.balance) for p in points],
            low=[scale(p.low) for p in points],
            high=[scale(p.high) for p in points],
        )

    return ForecastPreviewOut(
        start=scale(forecast.starting_balance),
        rules=preview(forecast.days),
        chronos=preview(forecast.chronos) if forecast.chronos else None,
    )


async def cached_forecast(session: AsyncSession, days: int, currency: str) -> ForecastOut:
    """The forecast from the cache if nothing has synced since it was computed; otherwise compute,
    store and commit it. Raises NoForecastData."""
    version = await connections_repo.latest_change(session)
    if version is None:
        raise NoForecastData(f"No synced {currency} accounts to forecast. Run POST /sync first.")
    stored = await forecast_cache_repo.get_forecast(session, currency, days, version)
    # A result stored before the model was installed lacks the Chronos-2 line: compute again.
    if stored is not None and (stored.get("chronos") is not None or _chronos() is None):
        return ForecastOut.model_validate(stored)

    result = await forecast_total(session, days, currency)
    await forecast_cache_repo.put_forecast(
        session, currency, days, version, result.model_dump(mode="json")
    )
    await session.commit()
    return result


@lru_cache(maxsize=1)
def _chronos() -> Chronos2 | None:
    """The Chronos-2 model, loaded once per process, or None if its file isn't installed."""
    path = get_settings().chronos_model_path
    return Chronos2(path) if path.is_file() else None


def _pence(amount: Decimal) -> Decimal:
    """Round to whole pence for display; the forecast itself keeps full precision."""
    return amount.quantize(Decimal("0.01"))
