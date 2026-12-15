"""Request body for POST /api/reveal."""

from pydantic import BaseModel, Field


class RevealIn(BaseModel):
    """The PIN typed to show real amounts."""

    pin: str = Field(pattern=r"^\d{4,8}$")
