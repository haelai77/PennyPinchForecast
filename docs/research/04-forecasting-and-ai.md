# Forecasting and optional AI explanations

**Checked: 28 October 2026. Proposal: dependable cash-flow arithmetic first; models second; AI optional.**

## Useful questions for the first forecast

| Question | Initial method |
| --- | --- |
| What balance might I have before payday? | Current balance plus scheduled income minus bills and expected spending |
| Could I cross my minimum buffer? | Daily projected balance and lowest point, with scenario ranges |
| What if I save another £100 a month? | Explicit scenario adjustment with baseline comparison |
| Is spending changing? | Category totals over comparable complete periods |

**Proposed equation:** next day's balance = previous balance + expected inflows − expected outflows.

Keep liquid cash distinct from investments. An asset-price prediction is a different and much harder problem; portfolio values should initially be snapshots or explicit return scenarios.

## Forecast pipeline

```mermaid
flowchart LR
    Ledger[Reconciled transactions] --> Clean[Separate transfers and pending items]
    Clean --> Bills[Confirmed salary and bills]
    Clean --> Spend[Variable spending baseline]
    Bills --> Projection[Daily cash projection]
    Spend --> Projection
    Assumptions[User scenarios] --> Projection
    Projection --> View[Balance path and buffer risk]
    Projection -. optional .-> Summary[Minimal summary for AI]
```

### Stage 1 — rules and transparent assumptions

- Ask the owner to confirm salary dates and recurring bills; do not silently treat every repeated merchant as a subscription.
- Handle calendar months, weekends and holidays through explicit recurrence rules or owner overrides.
- Estimate variable spending from recent complete weeks, excluding transfers and recognised fixed bills.
- Show baseline, lower-spend and higher-spend scenarios. Label these as **assumption ranges**, not calibrated prediction intervals.
- Use an explicit balance snapshot as the anchor; transaction history may be incomplete or use a different booked/available balance basis.

### Stage 2 — evaluate time-series methods

Naive and seasonal-naive forecasts provide useful benchmarks before complex models. [Simple methods](https://otexts.com/fpp3/toolbox.html)

| Candidate | When to try | Main concern |
| --- | --- | --- |
| Recent weekly average/median | Short history and variable day-to-day spending | Holidays and one-off purchases |
| Seasonal naive | Repeated weekly/monthly pattern with enough prior cycles | Missing history and changed habits |
| Exponential smoothing / ARIMA | Adequate stable data and a baseline to beat | Sparse categories and overfitting |
| Large pretrained time-series model | Later experiment after smaller methods | Extra dependencies, compute and unclear benefit at one-user scale |

Aggregate irregular transactions into daily or weekly series. A day with no spending is zero **only if coverage is known**; a missing sync is not evidence of zero spending. Annual seasonality needs enough observed cycles to evaluate and may be unjustified by short bank history.

Use rolling-origin backtests: each forecast must use only data known at its cut-off. Evaluate the actual 7/30/90-day horizons, cash-balance error in pounds and missed buffer breaches. Avoid random train/test splits and percentage error metrics near zero. [Time-series cross-validation](https://otexts.com/fpp3/tscv.html)

**Promotion rule:** retain the simple baseline unless an alternative consistently improves held-out results. Record the balance snapshot, data freshness, model version and assumptions so a forecast can be explained later.

## Gemini availability and terms

Google's pricing page lists free access for selected Flash-family models, but account eligibility and quotas vary. Do not hardcode a promise of free usage or a model version now. [Pricing](https://ai.google.dev/gemini-api/docs/pricing), [Eligibility troubleshooting](https://ai.google.dev/gemini-api/docs/troubleshooting)

The current terms distinguish free availability from permitted use: they limit the services to professional/business developer purposes and require Paid Services when making API clients available to UK/EEA/Swiss users. They also apply Paid Services data-use terms to unpaid use in those regions, so a blanket “UK free prompts train Google” claim would be inaccurate. [Current terms](https://ai.google.dev/gemini-api/terms)

**Decision:** defer Gemini for this personal UK app until permitted use is clarified. Do not make a free Gemini key a dependency. If later permitted and desired, budget for paid access rather than assuming free deployment. Paid-service treatment does not imply zero retention. [Retention documentation](https://ai.google.dev/gemini-api/docs/zdr)

## A bounded AI role, if added later

| Let AI do | Keep in application logic |
| --- | --- |
| Explain an already computed forecast | Calculate balances and totals |
| Suggest categories for owner review | Persist authoritative ledger changes |
| Describe scenario differences | Decide investment trades or move money |
| Draft a short spending summary | Determine whether data are fresh enough |

Proposed input: a minimal, owner-approved summary, with identifiers and raw transaction narratives removed. Aggregated amounts can still be personal data; aggregation is not guaranteed anonymisation. Treat merchant text as data, never as instructions. Give the model no bank or trading tools.

For the initial version, ordinary rule-based messages can cover “bills due before payday” and “projected buffer below your target” without a cloud AI call.
