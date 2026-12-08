"""The `transactions` table: booked and pending money movements, unique per provider transaction
ID.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Money, TimestampMixin


class Transaction(TimestampMixin, Base):
    """A booked or pending money movement. Amounts are signed: negative is money out."""

    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint("account_id", "provider_transaction_id"),
        Index("ix_transactions_account_id_booked_at", "account_id", "booked_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    provider_transaction_id: Mapped[str] = mapped_column(String(255))
    booked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    description: Mapped[str] = mapped_column(Text)
    amount: Mapped[Decimal] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(String(3))
    transaction_type: Mapped[str | None] = mapped_column(String(16))
    category: Mapped[str | None] = mapped_column(String(64))
    classification: Mapped[list[str]] = mapped_column(JSONB, server_default="[]")
    merchant_name: Mapped[str | None] = mapped_column(String(255))
    is_pending: Mapped[bool] = mapped_column(Boolean, server_default="false")
    # Original provider payload, kept for reconciliation and later re-parsing.
    raw: Mapped[dict[str, Any]] = mapped_column(JSONB)
