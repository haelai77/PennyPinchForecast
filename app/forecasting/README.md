# Forecasting

Pure functions over a day-by-day history: no database, no HTTP. `services/forecast.py` feeds them from Postgres for `GET /forecast`; `scripts/backtest_forecasts.py` feeds them for the backtest.

| File | Purpose |
| --- | --- |
| `series.py` | `Txn`, `AccountHistory`; `daily_balances()` rebuilds each day's balance backwards from one known balance; `total_daily_balances()` adds accounts up, so transfers between your own accounts cancel. |
| `recurring.py` | Finds payments on a schedule and projects them. **Monthly:** one per calendar month within a 7-day stretch (the month treated as a circle, so the 30th, 31st and 1st are close). **Interval:** a steady gap of 7–120 days, or about a year. Bills (direct debit, standing order, bill payment) need 3 payments (2 if yearly); anything else needs 4. Stopped once 1.25 periods overdue. |
| `methods.py` | `naive` and `drift` (benchmarks); `baseline`: recurring payments on their dates (weekend paydays on the Friday before) plus the everyday rate (median of the last twelve 30-day totals of everything else, ÷ 30); `error_band`: an 80% range from how far past forecasts were off. |
| `chronos.py` | `Chronos2`: Amazon's pretrained Chronos-2 run from an ONNX file on CPU (no PyTorch). It reads the last 512 days of the total balance plus three known-future inputs: the recurring flow (paid in the past, the rules' schedule ahead), a payday flag and the day of the month. It returns the median and the 10th–90th percentile range. The input layout copies `Chronos2Pipeline`, and its forecasts match the PyTorch backtest to within 4p on all 228 start dates. |

## Backtest

```bash
uv sync --group research          # TimesFM 3 + CPU-only PyTorch, ~1 GB, plus 1.3 GB of weights on first run
uv run python -m scripts.backtest_forecasts
```

Forecasts 30 days from a start date every week (each with at least a year of history), using only what was known then, and scores naive, drift, seasonal naive, the rules baseline and TimesFM 3 against what happened. Writes plots and a CSV to `reports/`, which is gitignored because it contains real balances.

## Why this forecast

Chosen by rolling backtest: a 30-day forecast from every week since mid-2022 (228 start dates, each with a year of history), scored against what happened. The **clean** set is the 44 start dates from 2026, when every account is visible; earlier dates include Trading 212 deposits from Chase before Chase's open-banking history begins, which look like money from nowhere.

| Method | All: error / lowest / bias | Clean: error / lowest / bias |
| --- | --- | --- |
| naive (flat) | £1,613 / £1,068 / −£630 | £1,326 / £372 / −£1,039 |
| TimesFM 3 on the balance | £1,551 / £990 / −£629 | £1,232 / £336 / −£858 |
| previous rules (clipped daily mean) | £1,480 / £1,038 / −£243 | £991 / £396 / −£323 |
| **current rules** | **£1,451** / £1,029 / **−£126** | **£945** / £413 / **−£83** |
| best TimesFM hybrid, averaged with the rules | £1,461 / £1,051 / −£187 | £922 / £388 / −£101 |

- **Monthly-median everyday rate.** The clipped daily mean threw away inflows that arrive about once a month (transfers in, refunds), so forecasts ran low. Thirty-day totals keep them at their usual size; the median of twelve still ignores a one-off month.
- **Friday paydays.** UK employers pay on the previous working day when payday falls at the weekend.
- **Stopped after 1.25 periods** rather than 1.5: cancelled payments stop being projected sooner.
- **TimesFM isn't used by the app.** Its best variant (forecasting the everyday flow, averaged with the rules) gains about 2.5% on the clean dates, loses slightly on all dates, and its ranking swings with the context length: within noise for 44 overlapping windows (about 10 independent months), and not worth a 2.5 GB image. It stays in `scripts/backtest_forecasts.py` as a benchmark.
- **No other model beat the rules either.** On their own, Chronos-Bolt, Chronos-2 and TimesFM 2.5 (both also tried with the scheduled payments as known-future inputs), TiRex, Moirai 1 and 2, and Toto were all worse than the rules on all dates, by £30–£300. Averaged with the rules, the best of them (Moirai 2) was £14 better on the clean dates, a gain smaller than the noise (paired bootstrap 90% interval −£41 to +£14), and it was worse on all dates. TimesFM 2.5's covariate mode, which fits a regression on the scheduled payments and forecasts what is left, was worse still: £1,100–£1,900 on the clean dates. Classical and ML methods (ETS, ARIMA, gradient boosting on the everyday flow) did no better. Blending the rules with the flat forecast gives a better lowest point (£302 vs £413 on the clean dates), but it costs accuracy everywhere else and pushes the bias to −£231, so it isn't used.
- **Chronos-2 is shown next to the rules, not instead of them.** It came closest of the models when given the scheduled payments as known-future inputs. Averaged with the rules it scored £913 on the clean dates, against £945 for the rules alone, which is within noise. On its own it scored £991 there and £1,633 on all dates, so the rules stay the headline number. Its own 80% range (the model's 10th–90th percentiles) covered 79% of outcomes on all dates and 88% on the clean dates, so it runs slightly wide. It runs as the fp32 ONNX export, which adds about 550 MB instead of the 1.3 GB that PyTorch would. The int8 version moved forecasts by £180 on average and scored worse, so it isn't used. `scripts/download_chronos.py` pins the file and checks its SHA-256. Without the file, `GET /forecast` returns the rules only.
- **Range, not probability.** The 80% range from past errors covers 82% of real outcomes on the clean dates. A "chance of dropping below £X" scored no better than always quoting the historical rate, so it isn't shown.
