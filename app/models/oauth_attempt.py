"""The `oauth_attempts` table: pending bank authorisations, stored as a hash of the OAuth state."""

from datetime import datetime

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class OAuthAttempt(Base):
    """A pending bank authorisation; consumed once by the callback."""

    __tablename__ = "oauth_attempts"

    # SHA-256 of the state value, so the raw state only exists in the cookie and URL.
    state_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
