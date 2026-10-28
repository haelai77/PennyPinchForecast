# Viability at a glance

**Researched: 28 October 2026 · Scope: one person, UK accounts, laptop hosting.**

## Decision

**Proceed with a local-first tracker, keeping bank-provider selection open.** The requirement is ongoing £0 access to Chase UK and first direct. Investigate GoCardless for its published match to both banks, Enable Banking for its free personal terms, and Yapily only as a limited trial alternative. No ongoing free provider for both is confirmed. See the [bank-specific comparison](05-free-provider-comparison.md).

| Capability | Verdict | Basis / next condition |
| --- | --- | --- |
| Transactions and categorisation | Viable | Local storage and manual entry/import provide an independent starting point. Exact bank export formats still need checking. |
| Direct Chase UK API | Poor fit | Live dedicated interface requires regulated TPP onboarding and certificates. [Details](01-bank-connectivity.md#direct-bank-access) |
| Direct first direct API | Poor fit | Official customer guidance describes access through regulated providers, rather than a personal developer key. [Details](01-bank-connectivity.md#direct-bank-access) |
| Automated bank sync at £0 | Unproven | GoCardless lists both banks but new-user/free access is unresolved. Enable Banking's free hosted UK availability is unresolved despite an announced first direct integration. [Comparison](05-free-provider-comparison.md) |
| Trading 212 | Promising | Official API supports Invest and Stocks ISA; select read-only permissions. [Details](02-trading-212.md) |
| Laptop plus own subdomain | Viable | A tunnel can reach the laptop without inbound router ports; authentication remains necessary. [Details](03-hosting-and-dns.md) |
| Cash-flow forecasting | Viable | Start with salary, bills, spending assumptions and scenarios. [Details](04-forecasting-and-ai.md) |
| Free Gemini tips in the UK app | Do not assume | Current terms impose restrictions beyond model pricing; keep optional and resolve eligibility first. [Details](04-forecasting-and-ai.md#gemini-availability-and-terms) |

## The two gates that matter most

```mermaid
flowchart TD
    A[Check personal production eligibility] --> B{Both banks supported?}
    B -->|Yes| C[Prove consent and retrieve a small sample]
    B -->|One or neither| D[Use imports for missing coverage]
    C --> E[Compare balances and transactions with statements]
    D --> E
    E --> F[Build tracker and baseline forecast]
```

**Gate 1 — data:** obtain evidence of usable transactions from each actual account. A bank logo, sandbox response or broad UK coverage claim does not prove this.

**Gate 2 — access:** verify the intended hostname, DNS authority and authentication approach before publishing anything. The existing GitHub Pages site can remain separate.

## Cost expectations

| Item | Planning assumption |
| --- | --- |
| Application and database | No additional service bill if run locally; power and maintenance remain costs. |
| Bank provider | Target is ongoing £0. No paid contract assumed; compare GoCardless and Enable Banking against bank coverage and eligibility. Yapily's limited trial does not meet ongoing £0 use. |
| Remote access | Compare a tunnel plus identity gate with a private device network. Recheck plan limits before setup. |
| AI | Optional; no promise of a free deployed integration. |

## Boundaries of this research

This is a documented feasibility assessment, not a successful live integration. The GoCardless official coverage sheet and Enable Banking public account-linking list were inspected, alongside provider terms and support material. No authenticated directory or bank account was accessed. Coverage and free-tier eligibility are reported separately in the [provider comparison](05-free-provider-comparison.md).
