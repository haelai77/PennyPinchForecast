"""The balance forecast: the rules baseline run on the total across all accounts in one currency,
and next to it Chronos-2 (a pretrained model) when its model file is installed.

Transfers between your own connected accounts cancel out in the total, so the forecast only
follows real income and spending. The forecast shows net worth: every account at what it's worth,
Trading 212 at market value. The maths runs on cash (Trading 212 as the money moved into it, so
share prices don't add noise), then the investments' gain over what was paid in is added on top:
each past day's real gain, and today's gain held flat into the future, since prices can't be
predicted.

Computing it takes a second or two (most of it is replaying past forecasts for the range), so
results are cached until the next sync changes the data.
"""

import logging
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import lru_cache

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.forecasting import methods
from app.forecasting.chronos import Chronos2
from app.forecasting.series import AccountHistory, Txn, daily_balances, total_daily_balances
from app.models import AccountKind
from app.repositories import accounts as accounts_repo
from app.repositories import balance_snapshots as balances_repo
from app.repositories import connections as connections_repo
from app.repositories import forecast_cache as forecast_cache_repo
from app.repositories import portfolio_values as portfolio_repo
from app.repositories import transactions as transactions_repo
from app.schemas.forecast import (
    ForecastDay,
    ForecastOut,
    ForecastPreviewOut,
    PastDay,
    PreviewLine,
    ScheduledPayment,
)

logger = logging.getLogger(__name__)

DEFAULT_DAYS = 30
DEFAULT_CURRENCY = "GBP"
HISTORY_DAYS = 365  # actual days sent with the forecast, for the chart to pan back through
PREVIEW_HISTORY_DAYS = 60  # the most recent of those in the public preview: less shape to share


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
        txns[account_id].append(Txn(booked_at.date(), amount, description, category, account_id))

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


async def market_gains(session: AsyncSession, currency: str) -> dict[date, Decimal]:
    """Per day, how much the investment accounts are worth above the money moved into them.

    From the first money moved in (no gain before the account existed). Days up to the last rebuild
    (POST /portfolio/rebuild) use its stored values, and later days the last balance synced that
    day. A later day without a sync takes the gain of the next day that has one.
    """
    gains: dict[date, Decimal] = defaultdict(Decimal)
    for row in await accounts_repo.list_accounts(session):
        account = row.account
        if (
            account.kind != AccountKind.INVESTMENT
            or account.currency != currency
            or not row.balance
        ):
            continue
        booked = await transactions_repo.booked_for_accounts(session, [account.id])
        txns = [Txn(t.booked_at.date(), t.amount, t.description, t.category) for t in booked]
        today = row.balance.as_of.date()
        stored = {
            v.day: v.value
            for v in await portfolio_repo.list_values(session, account.id, None, today)
        }
        first_day = min([t.day for t in txns] + [*stored, today])
        last_stored = max(stored, default=first_day - timedelta(days=1))
        paid_in_now = sum((t.amount for t in txns), Decimal(0))
        paid_in = daily_balances(txns, paid_in_now, today, first_day)

        known = {day: value - paid_in[day] for day, value in stored.items()}
        for synced in await balances_repo.balances_after(session, account.id, last_stored):
            paid_in_then = sum(
                (t.amount for t in booked if t.booked_at <= synced.as_of), Decimal(0)
            )
            known[synced.as_of.date()] = synced.current - paid_in_then
        known[today] = row.balance.current - paid_in_now

        gain = Decimal(0)
        for day in paid_in:
            if day > last_stored:
                gain = known[min(d for d in known if d >= day)]
            else:
                gain = known.get(day, gain)
            gains[day] += gain
    return dict(gains)


def _gain_on(gains: dict[date, Decimal], day: date) -> Decimal:
    """The investment gain on `day`: none before the first known day (nothing was invested, or
    no values are stored yet), and after the last one, the last one held."""
    if not gains or day < min(gains):
        return Decimal(0)
    return gains.get(day, gains[max(gains)])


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
    # Forecast on cash, then show net worth: add each day's investment gain on top.
    gains = await market_gains(session, currency)
    gain = gains[max(gains)] if gains else Decimal(0)  # today's, held flat into the future

    points = []
    for h, cash in enumerate(forecast.balances, start=1):
        balance = cash + gain
        low = high = None
        if band:
            low, high = _pence(balance + band[0][h - 1]), _pence(balance + band[1][h - 1])
        day = as_of + timedelta(days=h)
        points.append(ForecastDay(day=day, balance=_pence(balance), low=low, high=high))
    # The same days the line uses: pay due at a weekend arrives the working day before.
    scheduled = [
        ScheduledPayment(
            day=day,
            payee=item.key,
            amount=item.amount,
            category=item.category,
            account_id=item.account_id,
        )
        for day, item in forecast.payments
    ]
    lowest = min(points, key=lambda p: p.balance)
    model = get_chronos()
    chronos = None
    if model is not None:
        predicted = model.forecast(txns, balances, forecast, as_of, days)
        chronos = [
            ForecastDay(
                day=as_of + timedelta(days=h),
                balance=balance + gain,
                low=low + gain,
                high=high + gain,
            )
            for h, (balance, low, high) in enumerate(
                zip(predicted.median, predicted.low, predicted.high, strict=True), start=1
            )
        ]
    return ForecastOut(
        currency=currency,
        as_of=as_of,
        starting_balance=balances[as_of] + gain,
        market_gain=gain,
        everyday_per_day=_pence(forecast.everyday_per_day),
        days=points,
        scheduled=sorted(scheduled, key=lambda s: s.day),
        lowest=lowest,
        goes_below_zero=lowest.balance < Decimal(0),
        chronos=chronos,
        history=[
            PastDay(day=day, balance=_pence(balance + _gain_on(gains, day)))
            for day, balance in balances.items()
            if as_of - timedelta(days=HISTORY_DAYS) <= day < as_of
        ],
    )


def to_preview(forecast: ForecastOut) -> ForecastPreviewOut:
    """The forecast's shape without its amounts: every value moved onto one shared 0–1 scale. Only
    the last PREVIEW_HISTORY_DAYS of history are kept."""
    lines = [forecast.days] + ([forecast.chronos] if forecast.chronos else [])
    recent = forecast.history[-PREVIEW_HISTORY_DAYS:]
    values = [forecast.starting_balance, *(p.balance for p in recent)] + [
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
        history=[scale(p.balance) for p in recent],
        rules=preview(forecast.days),
        chronos=preview(forecast.chronos) if forecast.chronos else None,
    )


# Stored with each cached forecast. Raise it when the maths or the shape of a forecast changes, so
# forecasts computed by older code are worked out again rather than served.
CACHE_FORMAT = 4


async def cached_forecast(session: AsyncSession, days: int, currency: str) -> ForecastOut:
    """The forecast from the cache if nothing has synced since it was computed; otherwise compute,
    store and commit it. Raises NoForecastData."""
    version = await connections_repo.latest_change(session)
    if version is None:
        raise NoForecastData(f"No synced {currency} accounts to forecast. Run POST /sync first.")
    stored = await forecast_cache_repo.get_forecast(session, currency, days, version)
    # Results stored by older code, or before the model was installed, are computed again.
    if (
        stored is not None
        and stored.get("format") == CACHE_FORMAT
        and (stored.get("chronos") is not None or get_chronos() is None)
    ):
        return _with_sync_time(
            ForecastOut.model_validate(stored), await connections_repo.last_sync(session)
        )

    result = await forecast_total(session, days, currency)
    await forecast_cache_repo.put_forecast(
        session, currency, days, version, {**result.model_dump(mode="json"), "format": CACHE_FORMAT}
    )
    await session.commit()
    return _with_sync_time(result, await connections_repo.last_sync(session))


async def refresh_forecast(session: AsyncSession) -> None:
    """Recompute the cached default forecast after a sync. The synced data is already committed,
    so a failure here is logged rather than failing the sync; GET /forecast will retry it."""
    try:
        await cached_forecast(session, DEFAULT_DAYS, DEFAULT_CURRENCY)
    except NoForecastData:
        pass  # nothing synced in that currency yet
    except Exception:
        await session.rollback()
        logger.exception("Refreshing the cached forecast after a sync failed")


def _with_sync_time(forecast: ForecastOut, synced_at: datetime | None) -> ForecastOut:
    """The forecast with the last sync time, read fresh rather than from the cache."""
    return forecast.model_copy(update={"synced_at": synced_at})


@lru_cache(maxsize=1)
def get_chronos() -> Chronos2 | None:
    """The Chronos-2 model, loaded once per process, or None if its file isn't installed."""
    path = get_settings().chronos_model_path
    return Chronos2(path) if path.is_file() else None


def _pence(amount: Decimal) -> Decimal:
    """Round to whole pence for display; the forecast itself keeps full precision."""
    return amount.quantize(Decimal("0.01"))
