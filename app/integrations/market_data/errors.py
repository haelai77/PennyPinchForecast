"""Errors raised by the market data clients."""


class MarketDataError(Exception):
    """A price, rate or symbol lookup failed or came back in an unexpected shape."""
