# Schemas

Pydantic response models: the JSON the API returns. Routers build these from repository results, so ORM objects and internal columns (encrypted tokens, raw TrueLayer payloads) never reach a response.

| File | Purpose |
| --- | --- |
| `accounts.py` | `AccountOut` with its bank and newest `BalanceOut` (None before the first sync). |
| `transactions.py` | `TransactionOut` and `TransactionPage` (`items` plus `next_cursor`). |
| `forecast.py` | `ForecastOut`: daily balances, scheduled payments, everyday rate per day, lowest point, `goes_below_zero`. |
| `portfolio.py` | `PortfolioHistory` (daily value and cash) and `RebuildOut` (rebuilt vs live value, holdings mismatches). |
| `summary.py` | `MonthSummary`: per currency, bank balance, investments (kept separate), money in, money out, net and spending by category. |
| `goals.py` | `Plan`, the shape of the goals file, checked strictly so a misspelt `visible` is an error; `GoalsOut` and `Progress` for me, and the smaller `PublicGoalsOut` for visitors. |

Money is `Decimal`, so it is serialised as an exact string such as `"-12.3400"`, never a float. Amounts are signed: negative is money out.
