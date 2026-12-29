# Services

Steps that combine repositories and integrations, and own their transactions.

| File | Purpose |
| --- | --- |
| `connections.py` | `complete_connection(session, code, auth, http)`: exchange an authorisation code with the auth client, look up which bank it is for with a `TrueLayerDataClient`, encrypt the tokens and save the connection, then run the **first sync with full history** (banks allow more than 90 days only within five minutes of approval). A failed import keeps the connection. Returns a `ConnectedBank` summary with the `first_sync` result. |
| `tokens.py` | `encrypt_tokens()` for storage, and `get_valid_access_token(connection, auth)`: when fewer than two minutes remain, refreshes in **its own short transaction** under a `FOR NO KEY UPDATE` row lock (10 s lock timeout), so the caller's session is never committed or rolled back. Raises `ReconnectRequired` when TrueLayer refuses (`invalid_grant`/401); lets other TrueLayer errors through. Call it before updating the connection row yourself. |
| `sync.py` | `sync_all()` / `sync_connection()`: copy accounts, balances and booked and pending transactions from TrueLayer into Postgres. Fetches everything first with no transaction open, then writes it all in **one transaction** under the connection's row lock. Idempotent: accounts and booked transactions are upserted by TrueLayer ID, balances are unique per timestamp, pending rows are replaced. Asks for history from a week before the newest booked item, never more than 89 days back; `full_history=True` (used only straight after connecting) asks for six years. `try_sync_connection()` turns TrueLayer failures into a result instead of an exception. If the bank refuses only the **account list** with `sca_exceeded` (Chase does this a few minutes after login, while still serving balances and transactions), sync carries on with the accounts already stored. Other Data API 401/403 → `ReconnectRequired`; so is a **gap**: if the last successful sync (or the connection, if never synced) is more than 82 days old (89-day window minus the 7-day overlap), sync refuses rather than leave missing months, because only a reconnect lets the bank share older history (a token refresh doesn't); one bank failing doesn't stop the others. |
| `schedule.py` | `sync_forever()`: the background sync, on when `AUTO_SYNC=true` (the live server only). Syncs everything once the last sync, by anyone, is six hours old: UK open banking rules allow at most four reads a day while the user isn't there. `sync_everything()` is the sync itself, shared with `POST /sync`, which passes the user's IP so the bank knows they are there. |
| `forecast.py` | `forecast_total()`: loads each account's booked history and newest balance, adds the accounts up (own transfers cancel), and runs the rules baseline. `load_account_histories()` is shared with the backtest script. The forecast shows net worth: the maths runs on cash, with investment accounts as the money moved into them (so deposits from a bank cancel out and share prices add no noise), then `market_gains()` adds each investment's gain over what was paid in on top (each past day's from the stored daily values, today's from the newest balance, held flat into the future). The same total as the accounts' balances today. When `models/chronos-2.onnx` exists it also runs Chronos-2 (loaded once, at start-up). `cached_forecast()` serves a stored result until the next sync changes the data version (the newest connection change), otherwise computes and stores it. |
| `trading212.py` | `sync_trading212()`: stores the account (kind `investment`), its cash movements, **trades** ("Buy 3 × FWRG (…)", category `TRADE`) and **dividends** as transactions, and its total value as a balance snapshot, then commits once. Trades only move cash into shares, so money totals and the forecast leave `TRADE` rows out. Failures become a `SyncResult` instead of an exception. |
| `chat.py` | `answer()`: the AI chat's loop. Sends the question to Gemini with its instructions and tools, runs the tools it asks for (SQL, charts, opening and moving pages), sends the results back and repeats until it answers, at most 8 times. For a click or typing it stops and the browser asks again with what happened, at most 10 per question. For a visitor it has no database login and only the tools for getting round the site. |
| `chat_prompts.py` | What the AI is told: `OWNER` (the page and the bank data) and `GUIDE` (for visitors: about Leo and the site). |
| `portfolio.py` | `rebuild_trading212()`: Trading 212 only reports today's value, so it replays every order, dividend and cash movement into daily holdings, prices them (Yahoo closes, ECB rates), stores one value per day in `portfolio_values`, and reports today's rebuilt value next to the live one plus any holdings that don't match. |
| `past_balances.py` | `past_balances()`: an account's balance a day, a week, 30 days and a year before the newest sync (one moment for every account, so transfers cancel out), for the changes on the page. Bank accounts work back from the newest balance through booked transactions, as far as those go; investments use the value recorded at the time, or the rebuilt daily one. |
| `summary.py` | `monthly_summary()`: a month's balance, money in and out, and spending by category, per currency (never summed across currencies). Pending transactions count: the money is already spent. |
| `goals.py` | The goals page: `my_goals()`, `public_goals()` (visible areas only), `tick()` and `save_plan()`. `Tracker` does the counting: the rings, how steady each habit is over four weeks, and `week_plan()`, the download. Nothing is ever reset: a tick is stored under the first day of the period it covers, so a new day, week or month starts with none. |
| `goal_periods.py` | What a goal's timing means ("Weekly", "By June", "Monthly, from April"), its last day, and the period a day falls in. An unknown wording is refused. |

## Sync, step by step

```mermaid
flowchart TD
    A[Load connection and newest booked time per account] --> B[Commit: no transaction open during network calls]
    B --> C[get_valid_access_token: refresh if needed]
    C --> D[Fetch accounts, balances, booked and pending transactions]
    D -->|401 / 403| X[ReconnectRequired]
    D -->|5xx or unreachable| Y[Unavailable: nothing written]
    D --> E[Lock connection row]
    E --> F[Upsert accounts]
    F --> G[Add balance snapshot if new]
    G --> H[Upsert booked transactions]
    H --> I[Delete pending rows, insert current pending]
    I --> J[Set last_synced_at]
    J --> K[Commit once]
```
