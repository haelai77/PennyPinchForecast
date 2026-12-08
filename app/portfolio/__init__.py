"""Portfolio history: pure functions that turn trades and cash flows into a value for each day.

`ledger` replays events into what was held each day; `valuation` prices those holdings.
No database, no HTTP: `services/portfolio.py` feeds them.
"""
