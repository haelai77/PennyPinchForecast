# PennyPinchForcast

A personal finance tracker for transactions, cash-flow forecasts and, eventually, investment visibility and optional AI explanations.

**Status: research and planning only · 28 October 2026.** Local Git repository; no remote, deployment or application code.

## Start here

| Document | What it answers |
| --- | --- |
| [Viability summary](docs/research/00-viability.md) | What is realistic, and what is still unproven? |
| [Bank connectivity](docs/research/01-bank-connectivity.md) | Can Chase UK and first direct supply transactions? |
| [Free provider comparison](docs/research/05-free-provider-comparison.md) | Which providers match those banks, and which free offers are usable with real data? |
| [Trading 212](docs/research/02-trading-212.md) | Which investment data can be read directly? |
| [Laptop hosting and DNS](docs/research/03-hosting-and-dns.md) | How can a private finance app coexist with the existing static website? |
| [Forecasting and AI](docs/research/04-forecasting-and-ai.md) | Which forecasts are useful, and where might Gemini fit? |
| [Project plan](docs/plans/01-project-plan.md) | What should be proved and built first? |

## Intended shape

```mermaid
flowchart LR
    Banks[Chase UK and first direct] --> Aggregator[Open Banking provider]
    Aggregator --> Local[App on laptop]
    Import[Manual imports] --> Local
    T212[Trading 212 read-only API] --> Local
    Local --> Store[(Local database)]
    Store --> Forecast[Cash-flow forecast]
    Forecast -. optional summary .-> AI[AI explanation]
```

The app is for its owner's accounts. It should work without AI and remain useful when a bank connection needs renewing. Keeping the laptop asleep or switched off means remote access and synchronisation are unavailable.

Research separates **verified provider statements**, **proposed design choices**, and **open questions**. No accounts have been registered, keys generated, banks connected or DNS records changed.
