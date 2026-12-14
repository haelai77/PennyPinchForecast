"""Keep one-time OAuth codes and state out of the server's access log."""

import logging

ACCESS_LOGGER = "uvicorn.access"


class RedactQueryString(logging.Filter):
    """Replace the query string of selected paths in uvicorn access log records.

    uvicorn logs (client, method, path_with_query, http_version, status) as the record's args.
    """

    def __init__(self, paths: frozenset[str]) -> None:
        """Store the paths whose query strings should be redacted."""
        super().__init__()
        self.paths = paths

    def filter(self, record: logging.LogRecord) -> bool:
        """Redact the query string if the record's path is one of ours; never drop a record."""
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str):
            path, has_query, _ = args[2].partition("?")
            if has_query and path in self.paths:
                record.args = (*args[:2], f"{path}?[redacted]", *args[3:])
        return True


def redact_query_strings(*paths: str) -> None:
    """Install the filter on uvicorn's access logger (once)."""
    logger = logging.getLogger(ACCESS_LOGGER)
    if not any(isinstance(f, RedactQueryString) for f in logger.filters):
        logger.addFilter(RedactQueryString(frozenset(paths)))
