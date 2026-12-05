"""Backtest the forecasts on your own synced history, TimesFM included, and plot the results.

For many past dates ("origins"), each method forecasts the next 30 days of the end-of-day total
across all accounts, using only what was known then. The forecasts are compared with what
actually happened.

    uv sync --group research
    uv run python -m scripts.backtest_forecasts

Writes reports/forecast_backtest.png, reports/forecast_example.png and a CSV. reports/ is
gitignored: it contains real balances.
"""

import asyncio
import csv
import time
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # draw to files, no window
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.core.db import get_sessionmaker  # noqa: E402
from app.forecasting import methods  # noqa: E402
from app.forecasting.series import AccountHistory, Txn, total_daily_balances  # noqa: E402
from app.models import BalanceSnapshot, Transaction  # noqa: E402

HORIZON = 30
STEP_DAYS = 7  # one origin a week
MIN_HISTORY_DAYS = 365  # every method gets at least a year of history
TIMESFM_CONTEXT = 1024  # days of history given to TimesFM
REPORTS = Path(__file__).resolve().parents[1] / "reports"
MAIN_METHODS = ("rules baseline", "TimesFM 3")  # drawn thicker than the benchmarks
COLOURS = {
    "actual": "#222222",
    "naive": "#9aa0a6",
    "drift": "#f29900",
    "seasonal naive": "#a142f4",
    "rules baseline": "#1a73e8",
    "TimesFM 3": "#d93025",
}


async def load_accounts() -> list[AccountHistory]:
    """Each account's booked transactions and its newest balance, from the local database."""
    async with get_sessionmaker()() as session:
        rows = await session.execute(
            select(
                Transaction.account_id,
                Transaction.booked_at,
                Transaction.amount,
                Transaction.description,
                Transaction.category,
            ).where(Transaction.is_pending.is_(False))
        )
        txns_by_account: dict[int, list[Txn]] = {}
        for account_id, booked_at, amount, description, category in rows:
            txn = Txn(booked_at.date(), amount, description, category)
            txns_by_account.setdefault(account_id, []).append(txn)

        accounts = []
        for account_id, txns in txns_by_account.items():
            newest = await session.scalar(
                select(BalanceSnapshot)
                .where(BalanceSnapshot.account_id == account_id)
                .order_by(BalanceSnapshot.as_of.desc())
                .limit(1)
            )
            if newest is not None:
                accounts.append(AccountHistory(txns, newest.current, newest.as_of.date()))
    if not accounts:
        raise SystemExit("No synced data: connect a bank and POST /sync first.")
    return accounts


def seasonal_naive(balances: dict[date, Decimal], as_of: date, horizon: int) -> list[Decimal]:
    """Repeat the last `horizon` days of changes."""
    start = as_of - timedelta(days=horizon)
    return [
        balances[as_of] + balances[start + timedelta(days=h)] - balances[start]
        for h in range(1, horizon + 1)
    ]


def choose_origins(days: list[date]) -> list[date]:
    """One start date a week, each with a year of history behind it and 30 days after it."""
    return days[MIN_HISTORY_DAYS:-HORIZON:STEP_DAYS]


def forecast_all(
    balances: dict[date, Decimal], txns: list[Txn], origins: list[date]
) -> tuple[dict[str, np.ndarray], np.ndarray]:
    """Every method's 30-day forecast for every origin, plus TimesFM's quantile range.

    Returns ({method: array[origin, day]}, TimesFM quantiles array[origin, day, quantile]).
    """

    def as_array(paths: list[list[Decimal]]) -> np.ndarray:
        """Decimal paths to a float array for scoring and plotting."""
        return np.array([[float(v) for v in path] for path in paths])

    forecasts = {
        "naive": as_array([methods.naive(balances, o, HORIZON) for o in origins]),
        "drift": as_array([methods.drift(balances, o, HORIZON) for o in origins]),
        "seasonal naive": as_array([seasonal_naive(balances, o, HORIZON) for o in origins]),
        "rules baseline": as_array(
            [methods.baseline(txns, balances[o], o, HORIZON).balances for o in origins]
        ),
    }

    print("TimesFM 3: loading and forecasting…")
    import timesfm  # heavy, and only needed here

    started = time.time()
    model = timesfm.TimesFM3Forecaster.from_pretrained(device="cpu")
    history = [float(v) for v in balances.values()]
    contexts = [np.array(history[: i + 1][-TIMESFM_CONTEXT:]) for i in _indexes(balances, origins)]
    outputs = list(model.predict_batch(contexts, horizon=HORIZON, return_quantiles=True))
    forecasts["TimesFM 3"] = np.stack([out.forecast for out in outputs])
    print(f"TimesFM 3 done in {time.time() - started:.0f}s")
    return forecasts, np.stack([out.quantiles for out in outputs])


def _indexes(balances: dict[date, Decimal], origins: list[date]) -> list[int]:
    """Position of each origin in the day-by-day balance history."""
    position = {day: i for i, day in enumerate(balances)}
    return [position[o] for o in origins]


def actual_paths(balances: dict[date, Decimal], origins: list[date]) -> np.ndarray:
    """What really happened in the 30 days after each origin: array[origin, day]."""
    return np.array(
        [[float(balances[o + timedelta(days=h)]) for h in range(1, HORIZON + 1)] for o in origins]
    )


def score(forecasts: dict[str, np.ndarray], actual: np.ndarray) -> dict[str, dict]:
    """Mean absolute error per method: by day ahead, overall, and on the 30-day lowest point."""
    return {
        name: {
            "by_day": np.abs(f - actual).mean(axis=0),
            "overall": float(np.abs(f - actual).mean()),
            "lowest_point": float(np.abs(f.min(axis=1) - actual.min(axis=1)).mean()),
        }
        for name, f in forecasts.items()
    }


def write_csv(scores: dict[str, dict]) -> None:
    """One row per method: overall error, lowest-point error and error for each day ahead."""
    with open(REPORTS / "forecast_backtest.csv", "w", newline="") as f:
        writer = csv.writer(f)
        days = [f"day_{h}" for h in range(1, HORIZON + 1)]
        writer.writerow(["method", "mae", "lowest_point_mae", *days])
        for name, s in scores.items():
            writer.writerow([name, s["overall"], s["lowest_point"], *s["by_day"]])


def plot_errors(scores: dict[str, dict], origins: list[date]) -> None:
    """Left: error by days ahead. Right: overall and lowest-point error per method."""
    fig, (left, right) = plt.subplots(1, 2, figsize=(13, 4.8), width_ratios=[3, 2])
    for name, s in scores.items():
        width = 2.4 if name in MAIN_METHODS else 1.4
        left.plot(range(1, HORIZON + 1), s["by_day"], label=name, color=COLOURS[name], lw=width)
    left.set(title="Mean absolute error by days ahead", xlabel="days ahead", ylabel="error (£)")
    left.grid(alpha=0.3)
    left.legend(frameon=False)

    ranked = sorted(scores, key=lambda n: scores[n]["overall"])
    x = np.arange(len(ranked))
    colours = [COLOURS[n] for n in ranked]
    right.bar(
        x - 0.2, [scores[n]["overall"] for n in ranked], 0.4, color=colours, label="whole path"
    )
    right.bar(
        x + 0.2,
        [scores[n]["lowest_point"] for n in ranked],
        0.4,
        color=colours,
        alpha=0.45,
        label="lowest point",
    )
    right.set_xticks(x, ranked, rotation=25, ha="right")
    right.set(title="Average error over 30 days", ylabel="£")
    right.grid(axis="y", alpha=0.3)
    right.legend(frameon=False)

    fig.suptitle(
        f"30-day forecasts of the total across accounts, backtested on {len(origins)} "
        f"start dates ({origins[0]:%b %Y}–{origins[-1]:%b %Y})"
    )
    fig.tight_layout()
    fig.savefig(REPORTS / "forecast_backtest.png", dpi=140)


def plot_example(
    balances: dict[date, Decimal],
    origins: list[date],
    forecasts: dict[str, np.ndarray],
    quantiles: np.ndarray,
    actual: np.ndarray,
) -> None:
    """Every method's forecast for one origin: the most eventful month of the last two years."""
    recent = [i for i, o in enumerate(origins) if o >= origins[-1] - timedelta(days=730)]
    i = max(recent, key=lambda k: np.ptp(actual[k]))
    origin = origins[i]
    history = [origin - timedelta(days=d) for d in range(60, -1, -1)]
    future = [origin + timedelta(days=h) for h in range(1, HORIZON + 1)]

    fig, ax = plt.subplots(figsize=(12, 5))
    ax.plot(
        history + future,
        [float(balances[d]) for d in history + future],
        color=COLOURS["actual"],
        lw=2,
        label="actual",
    )
    ax.fill_between(
        future,
        quantiles[i][:, 0],
        quantiles[i][:, -1],
        color=COLOURS["TimesFM 3"],
        alpha=0.12,
        label="TimesFM 3 range (lowest–highest quantile)",
    )
    for name, f in forecasts.items():
        main = name in MAIN_METHODS
        ax.plot(
            future,
            f[i],
            color=COLOURS[name],
            lw=2 if main else 1.2,
            ls="-" if main else "--",
            label=name,
        )
    ax.axvline(origin, color="#999", lw=1, ls=":")
    ax.text(origin, ax.get_ylim()[1], "  forecast made", va="top", color="#666")
    ax.set(
        title=f"Example: forecast made on {origin:%d %b %Y} "
        "(the most eventful month of the last two years)",
        ylabel="total balance (£)",
    )
    ax.grid(alpha=0.3)
    ax.legend(frameon=False, ncol=3, fontsize=9)
    fig.tight_layout()
    fig.savefig(REPORTS / "forecast_example.png", dpi=140)


def main() -> None:
    """Load history, forecast from every origin, score, and write the CSV and plots."""
    accounts = asyncio.run(load_accounts())
    txns = [t for a in accounts for t in a.txns]
    balances = total_daily_balances(accounts)
    origins = choose_origins(list(balances))
    print(
        f"{len(accounts)} account(s), {len(txns)} transactions, "
        f"{min(balances)} → {max(balances)}, {len(origins)} origins"
    )

    forecasts, quantiles = forecast_all(balances, txns, origins)
    actual = actual_paths(balances, origins)
    scores = score(forecasts, actual)

    print(f"\n{'method':<16}{'error £':>10}{'lowest-point error £':>24}")
    for name in sorted(scores, key=lambda n: scores[n]["overall"]):
        print(f"{name:<16}{scores[name]['overall']:>10.2f}{scores[name]['lowest_point']:>24.2f}")

    REPORTS.mkdir(exist_ok=True)
    write_csv(scores)
    plot_errors(scores, origins)
    plot_example(balances, origins, forecasts, quantiles, actual)
    print(f"\nWritten to {REPORTS}")


if __name__ == "__main__":
    main()
