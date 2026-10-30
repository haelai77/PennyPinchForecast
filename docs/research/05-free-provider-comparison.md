# Free providers for Chase UK and first direct

**Updated: 30 October 2026 · Budget: ongoing £0 for real account data.**

## Inclusion rule

Only providers with documented ongoing free live access belong here. Paid offerings, temporary trials, free sandboxes and historical or unverified free tiers are excluded. Bank compatibility must be shown separately from price.

## Confirmed matches for both banks

**None verified.** This research has not established a provider that currently offers this UK individual ongoing free access to both Chase UK and first direct. There is no selected bank-sync provider.

## Documented free offering with coverage still unresolved

| Provider | Free live offering | Chase UK | first direct | Status for this project |
| --- | --- | --- | --- | --- |
| **Enable Banking** | Restricted production access to the owner's linked accounts for personal non-commercial use; account limits may apply | Not established | Integration announced, but availability through the free hosted service not established | **Free offering verified; target-bank eligibility unverified. Not a confirmed match.** |

Enable Banking explicitly advertises free access to linked accounts. Its terms and activation guide explain the personal-use arrangement. [Accounts API](https://enablebanking.com/accounts-api/), [Terms](https://enablebanking.com/terms/), [Activation guide](https://enablebanking.com/docs/api/linked-accounts)

Its [February 2026 changelog](https://enablebanking.com/blog/2026/03/05/enable-banking-changelog-february-2026) announces a first direct integration. However, the public [account-linking list](https://enablebanking.com/api/aspsps) inspected on 28 October returned no UK entries. A technology integration does not prove availability under the free hosted personal service. The public list may also differ from an authenticated application's list; UK eligibility remains unresolved.

## Next check

Confirm whether a UK-resident individual can link each target bank under the documented free personal arrangement, without a paid contract or their own regulated-TPP certificates. Record coverage separately for each bank before selecting a connector.

```mermaid
flowchart TD
    A[Documented ongoing free live offering] --> B{Target bank available to this individual?}
    B -->|Confirmed| C[Validate read-only balances and transactions]
    B -->|Unverified| D[Keep provider selection open]
    B -->|Unavailable| E[Use manual imports for that bank]
    D --> E
```

## Fallback within the budget

Use manual imports or manual entry for any bank without a confirmed free connection. These are application features, not additional providers. Exact export formats still need checking with each bank.

Do not introduce a paid provider or trial as a fallback. No signup, bank connection, provider contact or implementation has been performed.
