"""The `accounts` table: bank accounts and cards found under a connection."""

from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, ForeignKey, Identity, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.connection import Connection


class Account(TimestampMixin, Base):
    """A bank account or card exposed by a connection."""

    __tablename__ = "accounts"
    __table_args__ = (UniqueConstraint("connection_id", "provider_account_id"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    connection_id: Mapped[int] = mapped_column(ForeignKey("connections.id", ondelete="CASCADE"))
    provider_account_id: Mapped[str] = mapped_column(String(255))
    kind: Mapped[str] = mapped_column(String(16))  # an AccountKind value
    account_type: Mapped[str | None] = mapped_column(String(64))
    display_name: Mapped[str] = mapped_column(String(255))
    currency: Mapped[str] = mapped_column(String(3))
    provider_name: Mapped[str | None] = mapped_column(String(255))

    connection: Mapped["Connection"] = relationship(back_populates="accounts")
