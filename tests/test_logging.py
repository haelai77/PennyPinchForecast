"""Access-log redaction: OAuth codes and state never reach uvicorn's access log."""

import logging

from app.core.logging import RedactQueryString

FILTER = RedactQueryString(frozenset({"/api/connections/truelayer/callback"}))


def access_record(path: str) -> logging.LogRecord:
    """A uvicorn access log record for a GET of this path."""
    return logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        0,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:5000", "GET", path, "1.1", 200),
        None,
    )


def test_callback_query_string_is_redacted():
    record = access_record(
        "/api/connections/truelayer/callback?code=secret-code&state=secret-state"
    )

    FILTER.filter(record)

    message = record.getMessage()
    assert "secret" not in message
    assert "/api/connections/truelayer/callback?[redacted]" in message


def test_other_paths_are_left_alone():
    record = access_record("/health?verbose=1")

    FILTER.filter(record)

    assert "/health?verbose=1" in record.getMessage()
