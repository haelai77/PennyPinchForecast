# Portfolio

Pure functions that rebuild an investment account's value for each day. No database, no HTTP: `services/portfolio.py` fetches the inputs and stores the result.

| File | Purpose |
| --- | --- |
| `ledger.py` | `replay()`: trades (shares ± and GBP cash) and cash flows, applied in day order, into `Holdings` (shares and cash) at the end of every day. |
| `valuation.py` | `value_each_day()`: cash + Σ shares × close ÷ (units per £1), carrying the last price and rate over weekends and holidays. Raises if a holding has no price yet. |

The result is checked against reality: today's rebuilt value vs Trading 212's live value, and rebuilt shares vs its positions.
