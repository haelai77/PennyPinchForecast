"""Chronos-2, Amazon's pretrained forecasting model, run from an ONNX file on CPU.

The model reads the daily total balance together with three known-future inputs (covariates)
and returns 21 quantiles per day ahead:

  rec  the recurring flow: what the rules' streams actually paid each past day, then what the
       rules schedule ahead
  inc  1 on days when that flow is money in (payday), else 0
  dom  the day of the month

Input layout copied from chronos-forecasting 3.0 (`Chronos2Pipeline`), so forecasts match the
PyTorch backtest: one row per series (target first, then covariates in name order), NaN for
anything unknown, one shared group id so the model reads them together.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from math import ceil
from pathlib import Path

import numpy as np
import onnxruntime as ort

from app.forecasting import recurring
from app.forecasting.methods import BaselineForecast
from app.forecasting.series import Txn

CONTEXT_DAYS = 512  # history given to the model, as backtested
PATCH_DAYS = 16  # the model forecasts in blocks of 16 steps
QUANTILES = (0.01, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5)
QUANTILES += (0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95, 0.99)  # the model's 21 outputs
LOW, MEDIAN, HIGH = QUANTILES.index(0.1), QUANTILES.index(0.5), QUANTILES.index(0.9)


@dataclass(frozen=True)
class ModelForecast:
    """Chronos-2's forecast of the balance, one value per day ahead."""

    median: list[Decimal]  # predicted balance for each day ahead
    low: list[Decimal]  # 10th percentile: an 80% range together with `high`
    high: list[Decimal]  # 90th percentile


class Chronos2:
    """One loaded ONNX session. Loading takes about a second, so keep one per process."""

    def __init__(self, path: Path) -> None:
        """Load the model file (fp32 export from OpenSTEF/chronos-2-onnx)."""
        self._session = ort.InferenceSession(path, providers=["CPUExecutionProvider"])

    def forecast(
        self,
        txns: Sequence[Txn],
        balances: Mapping[date, Decimal],
        baseline: BaselineForecast,
        as_of: date,
        horizon: int,
    ) -> ModelForecast:
        """Forecast `horizon` days after `as_of` from the daily total `balances` (which must cover
        `as_of`) and the recurring streams the rules `baseline` found up to `as_of`."""
        past_days = [d for d in sorted(balances) if d <= as_of][-CONTEXT_DAYS:]
        future_days = [as_of + timedelta(days=h) for h in range(1, horizon + 1)]

        recurring_past = _recurring_flow(txns, baseline, past_days)
        recurring_future = [float(baseline.scheduled.get(d, 0)) for d in future_days]
        past = {
            "dom": [d.day for d in past_days],
            "inc": [float(v > 0) for v in recurring_past],
            "rec": recurring_past,
        }
        future = {
            "dom": [d.day for d in future_days],
            "inc": [float(v > 0) for v in recurring_future],
            "rec": recurring_future,
        }
        target = [float(balances[d]) for d in past_days]
        quantiles = self._run(target, past, future, horizon)
        return ModelForecast(*(_pounds(quantiles[i]) for i in (MEDIAN, LOW, HIGH)))

    def _run(
        self,
        target: list[float],
        past: dict[str, list[float]],
        future: dict[str, list[float]],
        horizon: int,
    ) -> np.ndarray:
        """Quantiles for the target row, shape (21, horizon)."""
        names = sorted(past)
        rows = np.array([target, *(past[n] for n in names)], dtype=np.float32)
        # The export needs whole 16-day patches: pad the oldest end with unknowns, as PyTorch does.
        context = np.full((len(rows), _whole_patches(rows.shape[1])), np.nan, dtype=np.float32)
        context[:, context.shape[1] - rows.shape[1] :] = rows
        padded = _whole_patches(horizon)
        known = np.full((len(context), padded), np.nan, dtype=np.float32)
        for row, name in enumerate(names, start=1):  # row 0, the target, stays unknown
            known[row, :horizon] = future[name]
        [out] = self._session.run(
            None,
            {
                "context": context,
                "attention_mask": (~np.isnan(context)).astype(np.float32),
                "group_ids": np.zeros(len(context), dtype=np.int64),
                "future_covariates": known,
                "future_covariates_mask": (~np.isnan(known)).astype(np.float32),
            },
        )
        return out[0, :, :horizon]


def _recurring_flow(
    txns: Sequence[Txn], baseline: BaselineForecast, days: Sequence[date]
) -> list[float]:
    """What the baseline's recurring streams paid on each of `days` (0 on days without one)."""
    streams = {(item.key, item.incoming) for item in baseline.items}
    flow = dict.fromkeys(days, 0.0)
    for t in txns:
        if t.day in flow and recurring.stream_key(t) in streams:
            flow[t.day] += float(t.amount)
    return list(flow.values())


def _whole_patches(days: int) -> int:
    """`days` rounded up to a whole number of 16-day patches."""
    return ceil(days / PATCH_DAYS) * PATCH_DAYS


def _pounds(values: np.ndarray) -> list[Decimal]:
    """Model output (float32) as pence-rounded Decimals."""
    return [Decimal(str(round(float(v), 2))) for v in values]
