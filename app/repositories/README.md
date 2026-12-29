# Repositories

Functions that read and write one table each. They take an `AsyncSession` and plain values, contain no HTTP or provider logic, and **never commit**: the caller decides the transaction.

| File | Purpose |
| --- | --- |
| `oauth_attempts.py` | Create a pending authorisation; consume it exactly once (`DELETE … RETURNING`). |
| `connections.py` | Upsert a bank connection (tokens arrive already encrypted); load one with a row lock (`FOR NO KEY UPDATE`, which still allows inserting accounts and transactions that reference it). A reconnect without a refresh token keeps the stored one. List connections; set `last_synced_at`; when any connection last changed (the data version for cached forecasts). |
| `accounts.py` | Upsert accounts by (connection, TrueLayer account ID), returning their IDs; newest booked transaction time per account (where the next sync starts); list accounts with their bank and newest balance (`DISTINCT ON`). |
| `balance_snapshots.py` | Add a balance unless one with the same timestamp exists (`ON CONFLICT DO NOTHING`); find the balance at a past moment. |
| `transactions.py` | Upsert booked transactions by TrueLayer ID; replace an account's pending rows. Pending items can change ID when booked, so keeping old ones would double count. List transactions newest first with **keyset paging** on `(booked_at, id)`; month totals and spending by category; booked history per account for the forecast. These money queries skip `TRADE` rows (buying or selling shares isn't income or spending). |
| `forecast_cache.py` | Get a cached forecast only if it was computed from the current data version; store one, replacing the previous result for that currency and length. |
| `goals.py` | The newest year's goals; store a year's goals, keeping its ticks; list, add and remove ticks (adding or removing twice changes nothing). |
| `analysis.py` | `run_query()`: runs the AI's SQL as the `analyst` login, which can only read the views in the `analysis` schema (migration 0008). Read-only, one SELECT, 5 seconds, 1,000 rows. The one module here that doesn't use the app's session. |
