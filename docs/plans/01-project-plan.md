# Project plan

**Prepared: 28 October 2026 · Proposed next work, not implemented.**

## Product goal

One private dashboard that answers: **what did I spend, what cash is available, and what could the next few weeks look like?** Runs from the owner's laptop when awake, with an eventual separate hostname under the existing domain.

**Bank-data budget: ongoing £0.** Provider selection must satisfy both cost and actual Chase UK/first direct coverage. Free sandbox access or a short live trial does not satisfy this requirement. See the [free-provider comparison](../research/05-free-provider-comparison.md).

## Proposed architecture

| Component | Initial direction | Reason |
| --- | --- | --- |
| App/backend | ASP.NET Core, with a simple server-rendered UI | One process and origin; practical in Rider. A proposal, not an inferred language preference. |
| Storage | SQLite, backend access only | Small local deployment; preserve an explicit backup/restore path |
| Ingestion | Source adapters into a shared transaction model | Bank APIs and imports can coexist |
| Forecasting | Scheduled cash-flow rules inside the app | No separate ML service or heavy background jobs initially |
| Remote access | Named tunnel plus owner authentication | Fits a stable subdomain without inbound ports |
| AI | Disabled initially | Core value survives without model access or cloud data sharing |

Confirm the stack before implementation; no packages, versions or scaffolding have been selected or installed.

## Milestones and acceptance criteria

| Phase | Deliverable | Done when |
| --- | --- | --- |
| **0. Feasibility** | Free-provider and hosting decisions | Eligibility, ongoing £0 cost and actual coverage are recorded for each target bank; otherwise choose an import fallback. Hostname and DNS authority are known. |
| **1. Local ledger** | Imports/manual input, accounts, categories, transactions | Reimport is safe; account totals reconcile; private data stay outside Git. |
| **2. Bank sync** | First proven bank, then second | Real balances/history reconcile; expiry, duplicates, partial failures and reconnects are handled. Missing banks retain an import path. |
| **3. Cash forecast** | Payday/bill calendar and scenario chart | Every projection can be traced to data and assumptions; transfers are excluded from spending; freshness is visible. |
| **4. Private remote access** | Stable HTTPS finance hostname | Owner can sign in remotely; strangers cannot read data; existing website still works; sleep/offline behaviour is understood. |
| **5. Investments** | Read-only Trading 212 snapshots/history | Supported account confirmed; cash movements and holdings reconcile without double-counting wealth. |
| **6. Model experiments / tips** | Backtests and optional explanation | Forecast beats the baseline where claimed; any AI use is permitted and explicitly enabled. |

Remote access can move earlier if required to test a bank callback, using the smallest protected test surface.

## Data design to agree before coding

- **Account:** stable local identity, source mapping, currency and last successful sync.
- **Transaction:** exact money representation, currency, booking/value dates, status, source ID, import provenance, category and transfer linkage.
- **Balance snapshot:** amount, balance type and timestamp; do not confuse available and booked balances.
- **Connection:** provider, account mappings, consent/session expiry and sync cursor; secrets stored separately.
- **Recurrence/scenario:** owner-confirmed amount/date rules, confidence and overrides.
- **Investment snapshot:** holdings, cash, prices and timestamp, separate from household cash.

Preserve enough source metadata to reconcile changes. Avoid binary floating-point money. Retain bank dates and timezone context; use Europe/London for the household calendar and explicit UTC timestamps for sync events.

## First bounded investigation after this research

1. Check GoCardless new-user access and ongoing £0 eligibility, given its official listing of both banks; also resolve Enable Banking's free hosted UK availability and Chase coverage. Consider Yapily only as a limited trial. Do not build a connector until its access conditions are established.
2. Confirm account products, history depth, renewal requirements and limits; record results without copying real financial data into documentation.
3. Inspect actual export options as fallback; choose a canonical import shape.
4. Confirm domain, authoritative DNS provider and hostname; document required future changes before making them.
5. Agree the stack and first useful screen, then begin implementation as a separate step.

## Verification to build into later work

| Scenario | Required result |
| --- | --- |
| Import/sync repeated | No duplicate money movements |
| Pending transaction booked or removed | No double-counted spending |
| Transfer between owned accounts | Net household spending unchanged |
| Expired consent / provider outage | Clear state; existing records remain readable |
| Laptop sleeps mid-sync | Restart resumes safely without corrupting data |
| Backup restored | Accounts, ledger and categories recover and reconcile |
| Unauthenticated remote request | No financial data returned |
| Forecast backtest | No future data, labels or known-later bill changes leak into training |

## Deferred scope

Payments, automated trading, multi-user access, always-on hosting, portfolio-price predictions, sophisticated ML and AI advice are outside the initial build. This keeps the first result small enough to finish and useful without every integration succeeding.

## Research dependencies

See [viability](../research/00-viability.md), [bank access](../research/01-bank-connectivity.md), [Trading 212](../research/02-trading-212.md), [hosting](../research/03-hosting-and-dns.md) and [forecasting/AI](../research/04-forecasting-and-ai.md) for evidence, diagrams and unresolved checks.
