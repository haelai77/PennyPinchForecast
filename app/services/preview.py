"""The public preview: the real page's shape with every amount and name taken out."""

from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories import accounts as accounts_repo
from app.repositories import connections as connections_repo
from app.repositories import transactions as transactions_repo
from app.schemas.preview import AccountPreview, PaymentPreview, PreviewOut
from app.services.forecast import (
    DEFAULT_CURRENCY,
    DEFAULT_DAYS,
    NoForecastData,
    cached_forecast,
    to_preview,
)

# A payment is big (named on the chart) if it's at least this share of the largest one: the page's
# own rule. Relative, not a £ line: a fixed line, with each payment's step on the 0–1 line, would
# pin down the scale and so the amounts; relative sizes the line's shape shows anyway.
BIG_SHARE = Decimal("0.1")


def _shares(balances: list[Decimal]) -> list[int]:
    """Each balance as a whole percent of their total; negatives count as nothing."""
    positive = [max(b, Decimal(0)) for b in balances]
    total = sum(positive, Decimal(0))
    return [round(100 * b / total) if total else 0 for b in positive]


async def build_preview(session: AsyncSession) -> PreviewOut:
    """The forecast's shape, each account's share, the recurring payments' timing and the number
    of transactions. Uses the cached default forecast, so visitors can't trigger new ones."""
    rows = await accounts_repo.list_accounts(session)
    shares = _shares([row.balance.current if row.balance else Decimal(0) for row in rows])
    index = {row.account.id: i for i, row in enumerate(rows)}
    banks: dict[str, str] = {}  # which banks I use stays private
    for row in rows:
        banks.setdefault(row.bank, f"Bank {len(banks) + 1}")

    try:
        forecast = await cached_forecast(session, DEFAULT_DAYS, DEFAULT_CURRENCY)
    except NoForecastData:
        forecast = None
    scheduled = forecast.scheduled if forecast else []
    largest = max((abs(p.amount) for p in scheduled), default=Decimal(0))
    payments = [
        PaymentPreview(
            x=(p.day - forecast.as_of).days,
            incoming=p.amount > 0,
            big=abs(p.amount) >= BIG_SHARE * largest,
            account=index.get(p.account_id) if p.account_id is not None else None,
        )
        for p in scheduled
    ]
    shape = to_preview(forecast) if forecast else None

    return PreviewOut(
        forecast=shape,
        accounts=[
            AccountPreview(
                bank=banks[row.bank],
                kind=row.account.kind,
                account_type=row.account.account_type,
                share=share,
            )
            for row, share in zip(rows, shares, strict=True)
        ],
        payments=payments,
        transaction_count=await transactions_repo.count_transactions(
            session, transactions_repo.TransactionFilter()
        ),
        synced_at=await connections_repo.last_sync(session),
    )
