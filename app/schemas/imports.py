"""Response model for POST /imports/chase."""

from datetime import date

from pydantic import BaseModel


class ImportOut(BaseModel):
    account_id: int
    account_name: str
    transactions: int  # rows written: new ones plus ones already imported
    period_start: date | None
    period_end: date | None
    balance_recorded: bool  # False when the balance was already known for that day
