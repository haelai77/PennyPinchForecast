"""Forecasting: pure functions over a day-by-day history. No database, no HTTP.

`series` turns transactions into daily balances, `recurring` finds and projects regular
payments, and `methods` holds the forecasts (naive and drift benchmarks, the rules baseline).
"""
