"""Fixed sets of values stored in string columns."""

from enum import StrEnum


class Provider(StrEnum):
    """Data aggregator a connection goes through (`connections.provider`)."""

    TRUELAYER = "truelayer"
    STATEMENT_IMPORT = "statement_import"  # uploaded statements (Chase UK): no tokens, no sync
    TRADING212 = "trading212"  # synced with an API key from settings, not OAuth tokens


class AccountKind(StrEnum):
    """`accounts.kind`: TrueLayer exposes bank accounts and cards through separate endpoints."""

    ACCOUNT = "account"
    CARD = "card"
    INVESTMENT = "investment"  # e.g. Trading 212: its value moves with markets
