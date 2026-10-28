# Trading 212: read-only investment visibility

**Checked: 28 October 2026. Verdict: a stronger direct-API fit than the banks.**

## Verified capability

The official public API is in beta, supports **Invest and Stocks ISA**, and offers separate demo/live environments. Account, position and historical-event endpoints can support portfolio visibility. Multi-currency support has limitations; do not assume responses cover every currency wallet. [Official API reference](https://docs.trading212.com/api/historical-events/transactions)

| Desired view | Proposed data source |
| --- | --- |
| Investment cash | Account cash endpoint |
| Holdings and portfolio snapshot | Positions and account data |
| Deposits/withdrawals and other cash movements | Historical transactions |
| Trade history | Historical orders |
| Investment income | Historical dividends |

The transactions endpoint concerns movements into/out of the investment account; it is **not a bank-card spending feed**. Historical lists are paginated; transaction history currently documents a limit of six requests per minute. Treat limits and schemas as endpoint-specific and recheck before coding. [Historical events](https://docs.trading212.com/api/historical-events/transactions)

## Account and credential constraints

Trading 212 lets the owner choose API permissions and optional IP restrictions. Its help centre describes an API key plus secret and states that the API is not currently available for SIPP accounts. [API-key guide](https://helpcentre.trading212.com/hc/en-us/articles/14584770928157-Trading-212-API-key)

**Proposed policy:** select only permissions needed to read account, portfolio and history data. Exclude order placement and every other write permission. Keep credentials outside Git and browser storage. Test on demo first, then validate a read-only live snapshot.

A laptop's outbound public IP can change between home Wi-Fi and other networks. IP restrictions therefore need an operating plan; the inbound tunnel does not automatically give outbound API requests a fixed source IP.

## Avoid double counting

```mermaid
flowchart LR
    Bank[Bank account] -->|Deposit: internal transfer| Cash[Trading 212 cash]
    Cash -->|Buy: asset conversion| Holdings[Holdings]
    Holdings -->|Dividend| Cash
    Holdings -. market movement .-> Value[Portfolio valuation]
```

**Proposed accounting:** a bank-to-broker deposit moves existing wealth; it is not household consumption. A purchase converts cash to an asset. Market gains change net worth but are not spendable bank cash. Keep portfolio valuation and cash-flow forecasts as separate views.

## Still to verify

- Which Trading 212 products the owner uses and whether each exposes API settings.
- Per-account credentials, accessible history and any incomplete fields.
- Whether current-currency limitations affect the owner's portfolio.
- How statement totals reconcile with API snapshots, fees and dividends.

No key was generated and no demo or live account was accessed.
