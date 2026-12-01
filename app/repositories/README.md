# Repositories

Functions that read and write one table each. They take an `AsyncSession` and plain values, contain no HTTP or provider logic, and **never commit**: the caller decides the transaction.

| File | Purpose |
| --- | --- |
| `oauth_attempts.py` | Create a pending authorisation; consume it exactly once (`DELETE … RETURNING`). |
| `connections.py` | Upsert a bank connection (tokens arrive already encrypted); load one with a row lock (`FOR NO KEY UPDATE`, which still allows inserting accounts and transactions that reference it). A reconnect without a refresh token keeps the stored one. |
