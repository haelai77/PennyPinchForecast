"""Importing uploaded Chase UK statements into the same tables sync uses.

Statements have no transaction IDs, so each row gets one from what it contains (day, amount,
description, running balance). Re-uploading an overlapping statement then updates the same rows
instead of adding duplicates.
"""

import hashlib
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime, time

from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.chase import Statement, StatementTransaction
from app.models import AccountKind, Provider
from app.repositories import accounts as accounts_repo
from app.repositories import balance_snapshots as balances_repo
from app.repositories import connections as connections_repo
from app.repositories import transactions as transactions_repo

CHASE_BANK_ID = "chase-uk"
# Chase's row labels → the TrueLayer-style categories the forecast understands.
CATEGORIES = {
    "Purchase": "PURCHASE",
    "Direct Debit": "DIRECT_DEBIT",
    "Standing Order": "STANDING_ORDER",
}


@dataclass(frozen=True)
class ImportResult:
    account_id: int
    account_name: str
    transactions: int  # rows written: new ones plus ones already imported
    period_start: date | None
    period_end: date | None
    balance_recorded: bool


async def import_chase_statement(session: AsyncSession, statement: Statement) -> ImportResult:
    """Store a parsed Chase statement under its account, then commit once."""
    connection_id = await connections_repo.get_or_create_tokenless_connection(
        session, Provider.STATEMENT_IMPORT, CHASE_BANK_ID, "Chase"
    )
    account = accounts_repo.AccountValues(
        # The account's name in the app, e.g. "Gold Mines", identifies it across statements.
        provider_account_id=statement.account_name.casefold(),
        kind=AccountKind.ACCOUNT,
        account_type="TRANSACTION",
        display_name=statement.account_name,
        currency="GBP",
        provider_name="Chase",
    )
    [account_id] = (await accounts_repo.upsert_accounts(session, connection_id, [account])).values()

    rows = _transaction_values(statement.transactions)
    written = await transactions_repo.upsert_booked(session, account_id, rows)
    balance_recorded = await _record_balance(session, account_id, statement)
    await connections_repo.mark_synced(session, connection_id, datetime.now(UTC))
    await session.commit()
    return ImportResult(
        account_id=account_id,
        account_name=statement.account_name,
        transactions=written,
        period_start=statement.period_start,
        period_end=statement.period_end,
        balance_recorded=balance_recorded,
    )


def _transaction_values(
    transactions: list[StatementTransaction],
) -> list[transactions_repo.TransactionValues]:
    """Statement rows as transaction rows, each with an ID built from its contents.

    The running balance keeps two identical £3 coffees on the same day apart; repeats of the same
    contents are also counted, just in case.
    """
    seen: Counter[tuple] = Counter()
    values = []
    for t in transactions:
        key = (t.day.isoformat(), str(t.amount), t.description, str(t.balance))
        seen[key] += 1
        digest = hashlib.sha256("|".join([*key, str(seen[key])]).encode()).hexdigest()[:32]
        values.append(
            transactions_repo.TransactionValues(
                provider_transaction_id=f"chase-{digest}",
                booked_at=datetime.combine(t.day, time(12), UTC),  # statements have dates only
                description=t.description,
                amount=t.amount,
                currency="GBP",
                transaction_type="CREDIT" if t.amount > 0 else "DEBIT",
                category=_category(t),
                classification=[],
                merchant_name=None,
                raw={"source": "chase_statement", "kind": t.kind},
            )
        )
    return values


def _category(t: StatementTransaction) -> str:
    """Chase's label as a category: a payment in is CREDIT, a payment out is TRANSFER."""
    if t.kind in CATEGORIES:
        return CATEGORIES[t.kind]
    if t.kind == "Payment":
        return "CREDIT" if t.amount > 0 else "TRANSFER"
    return t.kind.upper().replace(" ", "_") or "OTHER"


async def _record_balance(session: AsyncSession, account_id: int, statement: Statement) -> bool:
    """Save the statement's closing balance (or the last row's balance) as a snapshot."""
    if statement.closing_balance is not None and statement.period_end is not None:
        balance, day = statement.closing_balance, statement.period_end
    elif statement.transactions and statement.transactions[-1].balance is not None:
        balance, day = statement.transactions[-1].balance, statement.transactions[-1].day
    else:
        return False
    return await balances_repo.add_balance_snapshot(
        session,
        account_id,
        balances_repo.BalanceValues(
            current=balance,
            available=None,
            currency="GBP",
            as_of=datetime.combine(day, time(23, 59), UTC),
        ),
    )
