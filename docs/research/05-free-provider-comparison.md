# Free provider options for Chase UK and first direct

**Checked: 28 October 2026 · Requirement: ongoing £0 access to real transactions from the owner's two UK banks.**

## Recommendation

Investigate **GoCardless Bank Account Data** and **Enable Banking**, in that order for this specific bank pair. GoCardless has explicit evidence for both banks; Enable Banking has explicit free personal-use terms. **Neither has been verified to satisfy both requirements together for a new UK hobby project.**

**Yapily** is a third option for evaluating both banks, but its documented trial is temporary and personal eligibility is unconfirmed. It is not an ongoing free solution.

This replaces the earlier broad recommendation to start with Enable Banking. A few providers advertise something free; that does not establish a few free providers usable with these accounts.

## Side-by-side shortlist

| Provider | What is free? | Chase UK evidence | first direct evidence | Recommendation |
| --- | --- | --- | --- | --- |
| **GoCardless Bank Account Data / Nordigen** | Historical free offering; current £0 terms and new-user access **not verified** | Official coverage sheet lists `CHASE_CHASGB2L` | Same sheet lists `FIRST_DIRECT_MIDLGB22` | **Best bank-coverage match to investigate**, but first confirm a new personal account can obtain credentials at £0. [Coverage](https://docs.google.com/spreadsheets/d/1EZ5n7QDGaRIot5M86dwqd5UFSGEDTeTRzEq3D9uEDkM/edit), [API overview](https://docs.gocardless.com/docs/bank-account-data) |
| **Enable Banking** | Ongoing restricted production access to the owner's linked accounts under personal-use terms | No specific Chase integration established | Official February 2026 changelog announces First Direct GB integration | **Best documented free personal-use model**, but UK availability in that model is unresolved. [Terms](https://enablebanking.com/terms/), [Changelog](https://enablebanking.com/blog/2026/03/05/enable-banking-changelog-february-2026) |
| **Yapily** | Sandbox; a documented limited live trial, subject to eligibility | Listed on its official institutions status page | Listed on the same page | **Trial-only investigation**. Terms describe 60 days and 500 total API calls; corporate-domicile wording means an individual must not assume eligibility. No ongoing free entitlement established. [Institutions](https://status-institutions.yapily.com/), [Trial terms](https://www.yapily.com/legal/website-terms-of-use) |
| **Plaid** | Sandbox; its current free live Trial is for US/Canadian developers and institutions | US Chase access is not evidence for Chase UK | No free UK Trial coverage | **Exclude from the £0 UK shortlist**. UK/EU customers are offered Custom plans. [Billing](https://plaid.com/docs/account/billing/), [Trial eligibility](https://support.plaid.com/hc/en-us/articles/39994173227159-What-is-the-Plaid-Trial-plan) |
| **Salt Edge** | Free testing; current docs restrict Pending/Test status to fake banks and sandboxes | Live coverage not verified here | Live coverage not verified here | **Exclude as an established free production route**. [Testing and live access](https://docs.saltedge.com/), [Terms](https://www.saltedge.com/legal/terms_of_service) |
| **TrueLayer** | Sandbox | Not material to the eligibility blocker | Not material to the eligibility blocker | **Exclude**: its official policy explicitly rejects live personal/hobby projects. [Production policy](https://support.truelayer.com/hc/en-us/articles/51026317780881-Can-I-get-production-access-for-a-personal-project-I-built-in-Sandbox) |

“Listed” means provider-published coverage, not a successful connection to the owner's actual product. Eligibility, price and usable data are separate checks.

## 1. GoCardless: both banks listed, access is the gate

The coverage spreadsheet linked from GoCardless's API documentation was inspected directly, including its CSV export. Relevant rows:

| Field | Chase UK | first direct |
| --- | --- | --- |
| Provider display name | Chase Bank, country GB | First Direct, country GB |
| Institution ID | `CHASE_CHASGB2L` | `FIRST_DIRECT_MIDLGB22` |
| Private accounts | Yes | Yes |
| Maximum history listed | 395 days | 730 days |
| Pending transactions listed | No | Yes |

The sheet also says Chase authorisation requires a mobile device, its default browser and the Chase app; account details are available only in the first five minutes after connection. Treat those as provider-published limitations to test, not guaranteed behaviour or full history for every account. [Official coverage sheet](https://docs.google.com/spreadsheets/d/1EZ5n7QDGaRIot5M86dwqd5UFSGEDTeTRzEq3D9uEDkM/edit)

**Unresolved:** can a new individual obtain Bank Account Data credentials today, and is ongoing use of two bank connections free? Public integration docs still exist, but do not establish those commercial/onboarding conditions. The old product landing URL now redirects to general open-banking marketing. Conflicting third-party descriptions of closure/free access are not sufficient evidence either way.

**Suggested check:** verify the Bank Account Data portal's current new-user conditions before writing a connector. A general GoCardless payments account or payments sandbox is not proof of Bank Account Data access.

## 2. Enable Banking: free terms, conflicting UK signals

The personal-use terms explicitly permit free production access to linked accounts, with possible account-count limits. Linking/whitelisting an account and authorising the app are separate steps. [Terms](https://enablebanking.com/terms/), [Activation guide](https://enablebanking.com/docs/api/linked-accounts)

However, the public website's [account-linking bank list](https://enablebanking.com/api/aspsps), fetched without credentials on the research date, returned no `GB` or `UK` entries and neither target bank by name. Separately, the provider's [February changelog](https://enablebanking.com/blog/2026/03/05/enable-banking-changelog-february-2026) announces a first direct integration.

**Interpretation:** an integration existing in the provider's technology does not establish availability under its hosted free own-account service. A public list could also be incomplete or differ from an authenticated application's list. This is a specific unresolved discrepancy, not proof that every Enable Banking UK service is unavailable.

**Suggested check:** confirm that a UK-resident individual can link **both** Chase UK and first direct through restricted production at £0, without supplying their own regulated-TPP certificates. If first direct alone is available, use it there and keep Chase on imports or another source.

## 3. Yapily: a limited evaluation route

Its official status directory names both banks. Website terms describe a live trial of 60 calendar days with up to 500 combined Data/Payment API calls, subject to eligibility; sandbox data are fake. The wording is business-oriented and does not establish a perpetual free personal tier. [Status directory](https://status-institutions.yapily.com/), [Terms](https://www.yapily.com/legal/website-terms-of-use)

**Suggested check:** ask whether an individual can evaluate read-only AIS for both banks and what access costs after the trial. Only choose it for the long-term app if the ongoing price fits the budget. No provider has been contacted as part of this research.

## Decision path for a £0 project

```mermaid
flowchart TD
    A[Check GoCardless new-user access and price] --> B{Both banks usable at GBP 0?}
    B -->|Yes| C[Validate read-only data from each bank]
    B -->|No or unavailable| D[Confirm Enable Banking restricted UK coverage]
    D --> E{Both banks usable at GBP 0?}
    E -->|Yes| C
    E -->|Only one| F[API for supported bank and imports for the other]
    E -->|Neither| G[Imports while retaining a GBP 0 budget]
    H[Yapily limited live trial] -. evaluation only .-> C
```

## What would count as confirmed?

- New-user access is available to this individual, without a paid contract or self-held TPP licence.
- The permitted live tier costs £0 beyond an introductory period and accommodates the required accounts.
- The provider's actual connection flow exposes the owner's Chase UK and first direct products.
- Balances and transaction samples reconcile with the bank app/statement; renewal and refresh limits are acceptable.

No ongoing free provider for **both banks** has reached that standard in this research. The actionable suggestions above identify exactly what to check next rather than presenting free sandboxes as working bank feeds.
