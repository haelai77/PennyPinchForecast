"""What we hand Chronos-2 and how we read its answer. A fake session stands in for the model."""

from datetime import date, timedelta
from decimal import Decimal

import numpy as np

from app.forecasting import methods
from app.forecasting.chronos import HIGH, LOW, MEDIAN, Chronos2
from app.forecasting.series import Txn, daily_balances

AS_OF = date(2026, 11, 30)
HISTORY_DAYS = 390  # not a whole number of 16-day patches, on purpose
HORIZON = 30


class FakeSession:
    """Records the inputs and answers quantile q with the value 1000 × (index of q)."""

    def run(self, _outputs, inputs):
        """Return (rows, 21, future_length) where every value is its quantile index × 1000."""
        self.inputs = inputs
        rows, future = inputs["future_covariates"].shape
        levels = np.arange(21, dtype=np.float32)[None, :, None] * 1000
        return [np.broadcast_to(levels, (rows, 21, future)).copy()]


def run_model():
    """Six months of salary on the 28th plus daily coffee, forecast through a fake session."""
    salary = [Txn(date(2026, m, 28), Decimal("2000"), "ACME SALARY") for m in range(5, 12)]
    coffee = [Txn(AS_OF - timedelta(days=i), Decimal("-3"), f"CAFE {i}") for i in range(360)]
    txns = salary + coffee
    balances = daily_balances(
        txns, Decimal("1000"), AS_OF, AS_OF - timedelta(days=HISTORY_DAYS - 1)
    )
    baseline = methods.baseline(txns, balances[AS_OF], AS_OF, HORIZON)

    model = Chronos2.__new__(Chronos2)  # skip loading a real file
    model._session = session = FakeSession()
    return model.forecast(txns, balances, baseline, AS_OF, HORIZON), session.inputs


def test_target_and_covariates_go_in_as_one_group_with_unknowns_padded():
    _, inputs = run_model()
    context, known = inputs["context"], inputs["future_covariates"]

    assert context.shape == (4, 400)  # target + dom, inc, rec, padded to 25 whole patches
    assert np.isnan(context[:, :10]).all()  # the padding is "unknown", not zeros
    assert context[0, -1] == 1000  # the target row ends on today's balance
    assert (inputs["attention_mask"] == ~np.isnan(context)).all()
    assert (inputs["group_ids"] == 0).all()  # read together, as one forecast

    assert known.shape == (4, 32)  # 30 days ahead, rounded up to two patches
    assert np.isnan(known[0]).all()  # the future balance is what's being forecast
    assert np.isnan(known[:, 30:]).all()


def test_known_future_inputs_are_the_rules_schedule_and_calendar():
    _, inputs = run_model()
    dom, inc, rec = inputs["future_covariates"][1:, :HORIZON]
    payday = (date(2026, 12, 28) - AS_OF).days - 1  # 28 Dec 2026 is a Monday

    assert list(dom[:3]) == [1, 2, 3]  # 1, 2, 3 December
    assert rec[payday] == 2000 and inc[payday] == 1
    assert rec.sum() == 2000  # coffee is everyday spending, not a scheduled payment
    past_rec = inputs["context"][3]
    assert past_rec[-3] == 2000  # 28 Nov: the salary actually paid


def test_the_answer_is_the_median_and_80_percent_range_of_the_target():
    forecast, _ = run_model()

    assert len(forecast.median) == HORIZON
    assert forecast.median[0] == MEDIAN * 1000
    assert (forecast.low[0], forecast.high[0]) == (LOW * 1000, HIGH * 1000)
