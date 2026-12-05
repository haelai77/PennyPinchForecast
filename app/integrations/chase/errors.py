"""Errors raised while reading a Chase statement."""


class StatementParseError(ValueError):
    """The file isn't a Chase statement in a layout this parser understands."""
