"""Syncing Trading 212: cash movements (deposits, withdrawals, fees, interest) and account value.

The account is stored like a bank account, so a deposit from first direct appears as money out
there and money in here. Its balance snapshot is the account's total value at market prices.
"""

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.trading212 import (
    CashMovement,
    Trading212Client,
    Trading212Error,
    Trading212Unavailable,
)
from app.models import AccountKind, Provider
from app.repositories import accounts as accounts_repo
from app.repositories import balance_snapshots as balances_repo
from app.repositories import connections as connections_repo
from app.repositories import transactions as transactions_repo
from app.services.sync import SyncResult, SyncStatus

BANK_NAME = "Trading 212"
MONEY_OUT = {"WITHDRAW", "FEE"}  # always stored negative, whatever sign the API uses


async def sync_trading212(
    session: AsyncSession, client: Trading212Client, now: datetime | None = None
) -> SyncResult:
    """Fetch the account and its cash movements, then store them in one transaction."""
    now = now or datetime.now(UTC)
    try:
        summary = await client.account_summary()
        movements = await client.cash_movements()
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
    in_currency = [m for m in movements if m.currency == summary.currency]
    written = await transactions_repo.upsert_booked(
        session, account_id, [_transaction_values(m) for m in in_currency]
    )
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


def _transaction_values(m: CashMovement) -> transactions_repo.TransactionValues:
    """A cash movement as a transaction row."""
    amount = signed_amount(m)
    return transactions_repo.TransactionValues(
        provider_transaction_id=f"t212-{m.reference}",
        booked_at=m.date_time,
        description=f"Trading 212 {m.type.replace('_', ' ').lower()}",
        amount=amount,
        currency=m.currency,
        transaction_type="CREDIT" if amount > 0 else "DEBIT",
        category="TRANSFER" if m.type in {"DEPOSIT", "WITHDRAW", "TRANSFER"} else m.type,
        classification=[],
        merchant_name=None,
        raw=m.model_dump(mode="json", by_alias=True),
    )
