"""The `connections` table: one bank login, with its encrypted tokens and consent expiry."""

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, DateTime, Identity, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.account import Account


class Connection(TimestampMixin, Base):
    """One bank connection and its (encrypted) provider tokens.

    One row per bank (one login per bank): reconnecting the same bank replaces its tokens
    and keeps its accounts. A second login at the same bank would replace the first.
    """

    __tablename__ = "connections"
    __table_args__ = (UniqueConstraint("provider", "bank_id"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    provider: Mapped[str] = mapped_column(String(32))  # a Provider value
    bank_id: Mapped[str] = mapped_column(String(64))  # aggregator's bank ID, e.g. "ob-first-direct"
    bank_name: Mapped[str | None] = mapped_column(String(255))
    # Fernet-encrypted; see app/core/crypto.py. None for statement-import connections.
    access_token: Mapped[str | None] = mapped_column(Text)
    refresh_token: Mapped[str | None] = mapped_column(Text)
    access_token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consent_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    accounts: Mapped[list["Account"]] = relationship(
        back_populates="connection", cascade="all, delete-orphan", passive_deletes=True
    )
