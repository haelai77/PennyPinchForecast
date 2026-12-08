"""Syncing Trading 212: cash movements, trades, dividends and the account's value.

The account is stored like a bank account, so a deposit from first direct appears as money out
there and money in here. Trades are stored too ("Buy 3 × FWRG"), with the category TRADE so they
never count as spending. Its balance snapshot is the account's total value at market prices.
"""

from datetime import UTC, datetime
from decimal import Decimal

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.trading212 import (
    CashMovement,
    Dividend,
    Order,
    Trading212Client,
    Trading212Error,
    Trading212Unavailable,
)
from app.models import AccountKind, Provider
from app.repositories import accounts as accounts_repo
from app.repositories import balance_snapshots as balances_repo
from app.repositories import connections as connections_repo
from app.repositories import transactions as transactions_repo
from app.repositories.transactions import TRADE
from app.services.sync import SyncResult, SyncStatus

BANK_NAME = "Trading 212"
MONEY_OUT = {"WITHDRAW", "FEE"}  # always stored negative, whatever sign the API uses


async def sync_trading212(
    session: AsyncSession, client: Trading212Client, now: datetime | None = None
) -> SyncResult:
    """Fetch the account, cash movements, trades and dividends; store them in one transaction."""
    now = now or datetime.now(UTC)
    try:
        summary = await client.account_summary()
        movements = await client.cash_movements()
        orders = await client.orders()
        dividends = await client.dividends()
    except Trading212Unavailable as exc:
        return SyncResult(0, BANK_NAME, SyncStatus.UNAVAILABLE, message=str(exc))
    except Trading212Error as exc:
        return SyncResult(0, BANK_NAME, SyncStatus.FAILED, message=str(exc))

    connection_id = await connections_repo.get_or_create_tokenless_connection(
        session, Provider.TRADING212, f"trading212-{summary.id}", BANK_NAME
    )
    account = accounts_repo.AccountValues(
        provider_account_id=str(summary.id),
        kind=AccountKind.INVESTMENT,
        account_type="INVEST",
        display_name=BANK_NAME,
        currency=summary.currency,
        provider_name=BANK_NAME,
    )
    [account_id] = (await accounts_repo.upsert_accounts(session, connection_id, [account])).values()
    rows = [_cash_movement(m) for m in movements if m.currency == summary.currency]
    rows += [_trade(o) for o in orders if o.fill is not None and o.fill.type == "TRADE"]
    rows += [_dividend(d) for d in dividends]
    written = await transactions_repo.upsert_booked(session, account_id, rows)
    new_balance = await balances_repo.add_balance_snapshot(
        session,
        account_id,
        balances_repo.BalanceValues(
            current=summary.total_value,
            available=summary.cash.available_to_trade,
            currency=summary.currency,
            as_of=now,
        ),
    )
    await connections_repo.mark_synced(session, connection_id, now)
    await session.commit()
    return SyncResult(
        connection_id,
        BANK_NAME,
        SyncStatus.SYNCED,
        accounts=1,
        transactions=written,
        balances=int(new_balance),
    )


def signed_amount(m: CashMovement) -> Decimal:
    """A cash movement's effect on the account: withdrawals and fees negative, deposits positive,
    anything else as Trading 212 sends it."""
    if m.type in MONEY_OUT:
        return -abs(m.amount)
    if m.type == "DEPOSIT":
        return abs(m.amount)
    return m.amount


def _cash_movement(m: CashMovement) -> transactions_repo.TransactionValues:
    """A deposit, withdrawal, fee or interest payment as a transaction row."""
    amount = signed_amount(m)
    category = "TRANSFER" if m.type in {"DEPOSIT", "WITHDRAW", "TRANSFER"} else m.type
    description = f"Trading 212 {m.type.replace('_', ' ').lower()}"
    return _row(f"t212-{m.reference}", m.date_time, description, amount, m.currency, category, m)


def _trade(o: Order) -> transactions_repo.TransactionValues:
    """A filled buy or sell, e.g. "Buy 3 × FWRG". Buys spend cash, sells receive it."""
    fill = o.fill
    assert fill is not None
    buy = o.order.side == "BUY"
    instrument = o.order.instrument
    description = (
        f"{'Buy' if buy else 'Sell'} {abs(fill.quantity).normalize()} × {short(instrument.ticker)}"
    )
    if instrument.name:
        description += f" ({instrument.name})"
    amount = trade_cash(o)
    return _row(f"t212-fill-{fill.id}", fill.filled_at, description, amount, "GBP", TRADE, o)


def trade_cash(o: Order) -> Decimal:
    """The cash a filled trade moved, in pounds: negative for a buy, positive for a sell."""
    assert o.fill is not None
    value = o.fill.wallet_impact.net_value  # Trading 212 sends it positive either way
    return -value if o.order.side == "BUY" else value


def _dividend(d: Dividend) -> transactions_repo.TransactionValues:
    """A dividend paid into the account, e.g. "Dividend from VWRP"."""
    return _row(
        f"t212-div-{d.reference}",
        d.paid_on,
        f"Dividend from {short(d.ticker)}",
        d.amount,
        "GBP",
        "DIVIDEND",
        d,
    )


def short(ticker: str) -> str:
    """Trading 212's ticker without its market code: FWRGl_EQ → FWRG, FB_US_EQ → FB."""
    base = ticker.split("_")[0]
    return base[:-1] if base[-1:].islower() else base


def _row(
    provider_id: str,
    when: datetime,
    description: str,
    amount: Decimal,
    currency: str,
    category: str,
    source: BaseModel,
) -> transactions_repo.TransactionValues:
    """A transaction row with the original Trading 212 item kept in `raw`."""
    return transactions_repo.TransactionValues(
        provider_transaction_id=provider_id,
        booked_at=when,
        description=description,
        amount=amount,
        currency=currency,
        transaction_type="CREDIT" if amount > 0 else "DEBIT",
        category=category,
        classification=[],
        merchant_name=None,
        raw=source.model_dump(mode="json", by_alias=True),
    )
