# Chase UK and first direct connectivity

**Checked: 28 October 2026. Requirement: free live access to Chase UK and first direct.**

## Recommended provider checks

Start with the [free-provider comparison](05-free-provider-comparison.md), which separates cost, eligibility and evidence for each target bank.

1. **GoCardless Bank Account Data:** both banks appear in its official coverage sheet. Confirm new-user access and ongoing £0 terms before choosing it.
2. **Enable Banking:** free personal linked-account access is documented, and a first direct integration is announced. Its public account-linking list currently omits UK banks, so free UK access and Chase coverage remain unresolved.
3. **Yapily:** both banks appear on its official status directory. Treat its documented live trial as a limited evaluation option, not an ongoing free feed; personal eligibility also needs checking.

**No ongoing free provider for both banks is confirmed yet.** The comparison contains the evidence and exact next checks; none of these suggestions requires committing to an implementation now.

## Direct bank access

| Bank | Verified official position | Implication for this project |
| --- | --- | --- |
| Chase UK | AIS exposes accounts, balances, transactions and scheduled payments. Live access requires a UK FCA-authorised/registered TPP and a qualifying certificate; prospective providers can use specs and sandbox. [Chase TPP information](https://www.chase.co.uk/gb/en/information-for-tpps/) | A developer portal login alone does not grant access to your real transactions. |
| first direct | Open Banking supports account information sharing. Its guidance says accessing TPPs must be registered or authorised with the FCA. [first direct Open Banking](https://www.firstdirect.com/ways-to-bank/open-banking/) | No simple personal API-key route was established by the reviewed documentation. |

**Design conclusion:** use an established account-information provider rather than pursuing direct regulated onboarding for a hobby app. This conclusion concerns the documented access routes; it is not an assessment of every possible regulatory arrangement.

## Production access versus free testing

| Route | Evidence | Decision |
| --- | --- | --- |
| **Enable Banking** | Terms allow production access to linked accounts for private individuals' personal use, free within those terms; linked-account counts may be limited. [Terms](https://enablebanking.com/terms/) | **Conditional free candidate**. First direct integration is documented; free hosted UK access and Chase coverage are not established. |
| **TrueLayer** | Official support explicitly excludes personal, hobbyist and non-commercial projects from production, including single-user access to one's own accounts. [Production eligibility](https://support.truelayer.com/hc/en-us/articles/51026317780881-Can-I-get-production-access-for-a-personal-project-I-built-in-Sandbox) | **Reject for this use case** under current policy. A sandbox is not a path to personal live access. |
| **GoCardless Bank Account Data** | Its official coverage sheet lists both target banks as supporting private accounts. [Coverage sheet](https://docs.google.com/spreadsheets/d/1EZ5n7QDGaRIot5M86dwqd5UFSGEDTeTRzEq3D9uEDkM/edit) | **First bank-match check**. New-user eligibility and ongoing free terms remain unverified. |
| **Yapily** | Official status directory lists both target banks; website terms describe limited live evaluation. [Directory](https://status-institutions.yapily.com/), [Terms](https://www.yapily.com/legal/website-terms-of-use) | **Trial-only alternative**, subject to personal eligibility; not a verified ongoing free option. |
| **Plaid / Salt Edge** | Free offerings have regional or test-environment restrictions. | **Exclude from confirmed £0 UK live options**; see [comparison and sources](05-free-provider-comparison.md). |
| **Manual imports** | App can support an agreed tabular format independently of provider access. | **Fallback design**; first verify what each bank actually lets you export. Do not promise native CSV support from either bank yet. |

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
