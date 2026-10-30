# Chase UK and first direct connectivity

**Updated: 30 October 2026. Requirement: ongoing free live access to Chase UK and first direct.**

## Free provider scope

Only documented ongoing free live offerings are included in the [free-provider comparison](05-free-provider-comparison.md). Paid services, temporary trials, sandboxes and unverified free tiers are excluded.

**Enable Banking** documents free personal linked-account access, but its free hosted UK availability and coverage of both target banks remain unresolved. It is a conditional coverage investigation, not a selected provider.

**No ongoing free provider for both banks is confirmed.** Use manual imports for any bank without a verified free connection.

## Direct bank access

| Bank | Verified official position | Implication for this project |
| --- | --- | --- |
| Chase UK | AIS exposes accounts, balances, transactions and scheduled payments. Live access requires a UK FCA-authorised/registered TPP and a qualifying certificate; prospective providers can use specs and sandbox. [Chase TPP information](https://www.chase.co.uk/gb/en/information-for-tpps/) | A developer portal login alone does not grant access to your real transactions. |
| first direct | Open Banking supports account information sharing. Its guidance says accessing TPPs must be registered or authorised with the FCA. [first direct Open Banking](https://www.firstdirect.com/ways-to-bank/open-banking/) | No simple personal API-key route was established by the reviewed documentation. |

**Design conclusion:** use an established account-information provider rather than pursuing direct regulated onboarding for a hobby app. This conclusion concerns the documented access routes; it is not an assessment of every possible regulatory arrangement.

## Provider selection

See the [free-only comparison](05-free-provider-comparison.md) for documented free offerings and separate target-bank coverage checks. No paid or trial-only providers are recommended.

## What to prove with Enable Banking

Restricted production activation requires linking your own accounts in the control panel. That whitelisting step is separate from the application's normal bank-authorisation flow. [Linked-account instructions](https://enablebanking.com/docs/api/linked-accounts)

1. Confirm the private personal-use terms still apply to this project.
2. Inspect the current GB personal AIS directory for **Chase UK** and **first direct**, using provider-returned names rather than guessed identifiers.
3. Confirm the specific account products are available: current accounts, savings and credit cards may differ.
4. Link permitted accounts, then complete the separate application consent flow.
5. Record obtainable history, booked/pending behaviour, balances, consent expiry and sync limits for each bank.

The authenticated `GET /aspsps` endpoint accepts country, user type and service filters. Directory access requires an application-signed JWT; this research did not create credentials or call it. [API reference](https://enablebanking.com/docs/api/reference/)

## Illustrative Enable Banking connection flow

This illustrates one candidate; it does not mean the provider has been selected or UK restricted-mode access established.

```mermaid
sequenceDiagram
    actor Owner
    participant App as Laptop app
    participant Provider as Enable Banking
    participant Bank as Bank authentication
    Owner->>App: Connect a bank
    App->>Provider: Start authorisation with state and callback
    Provider-->>Owner: Authorisation URL
    Owner->>Bank: Authenticate and approve access
    Bank-->>Provider: Consent result
    Provider-->>App: Browser redirect with code and state
    App->>Provider: Exchange code for session
    App->>Provider: Fetch balances and transactions
```

This is the provider's documented AIS pattern, condensed for the proposed app. Validate the callback state before accepting the code; keep private keys and session material on the backend. [Authorisation flow](https://enablebanking.com/docs/api/reference)

## Data behaviours to design for

| Issue | Proposed handling |
| --- | --- |
| Limited history | Fetch the available backfill promptly after consent; retain locally and supplement with imports. History depth varies by bank. [Provider FAQ](https://enablebanking.com/docs/faq/) |
| Consent expires or is revoked | Show “reconnect required”; keep previously imported records and their last successful sync time. Never store bank-login credentials. |
| Pending becomes booked | Reconcile records rather than adding both to spending totals. Provider IDs can change; preserve source metadata and review ambiguous matches. |
| Duplicate imports and overlapping sync | Make repeated ingestion idempotent using provider/account IDs where available, plus conservative matching and import provenance. |
| Transfers between owned accounts | Retain both account movements but exclude the pair from consolidated spending/income. |
| Laptop offline | Resume from the last successful cursor/date with a small overlap; avoid claiming live balances. |

**Open question:** does the chosen provider's personal-use arrangement cover both actual accounts with acceptable history and renewal effort? Until verified, the app should have interchangeable data sources.
