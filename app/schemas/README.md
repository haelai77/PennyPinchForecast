# Schemas

Pydantic response models: the JSON the API returns. Routers build these from repository results, so ORM objects and internal columns (encrypted tokens, raw TrueLayer payloads) never reach a response.

| File | Purpose |
| --- | --- |
| `accounts.py` | `AccountOut` with its bank and newest `BalanceOut` (None before the first sync). |
| `transactions.py` | `TransactionOut` and `TransactionPage` (`items` plus `next_cursor`). |
| `forecast.py` | `ForecastOut`: daily balances, scheduled payments, everyday rate per day, lowest point, `goes_below_zero`. |
| `imports.py` | `ImportOut`: the account, rows written, statement period, whether a balance was recorded. |
| `summary.py` | `MonthSummary`: per currency, balance, money in, money out, net and spending by category. |

Money is `Decimal`, so it is serialised as an exact string such as `"-12.3400"`, never a float. Amounts are signed: negative is money out.
