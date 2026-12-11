# A03-05 / A02-23 — actual consumer integration review

Candidate 25238e13f03ec2f8f29345cbb2d276937134e047. A02 contract 21c9655159a315edf83c6a9a952afac5f22296b2. This is a separate research-only follow-up; no competing admission backend, no real admission. Direct execution of exact global-search.js blob 65276e01602a8c9b753fc3d4f6a3c80fe7eb8b16 found 7/7 expected behaviors: three synthetic grid listings searchable by ID and name, sector search, duplicate deduplication, missing priceStatus excluded, unlisted input not indexed, no implied instrument. Last three are limitations, not successful universal onboarding. Existing A03 homepage browser test uses intercepted grid listing and coverage responses. No new native scratch test has executed here.

| Capability | Existing consumer surface | Gate / finding |
|---|---|---|
| identity | Company detail / listing registry, instrument directory | Registry identity can render; instrument directory is separate OpenFIGI reference feed. Canonical proof pending. |
| price | Company detail / stocks | Dated quote eligibility separately gated; scratch no price. |
| historical_prices | Company detail / price-history | Separate licensed series; no scratch prices. |
| news | Company detail / News desk | Issuer-linked news index separate; no generated scratch news. |
| financials | Company detail / SEC and ESEF | Separate filing indexes; no fabricated facts. |
| sector | Road/Rail and Medicine registry filters; Aviation | Road uses Construction, Medicine uses Pharma & medtech and Healthcare services; Aviation lacks canonical listing consumer. |
| description | Company detail / global search | Search reads grid expansion only for priceStatus not_connected; original watchlist separately. |
| operating | Company detail / sector metrics | Operating metric evidence separate; no automatic data. |
| issuer_identity | Issuer identities / company detail | Signed canonical issuer linkage pending. |
| corporate_actions | Listing lifecycle / identity | Separate evidence; no scratch events. |
| earnings_dividends | Calendar / company research | Calendar observations separate; not applicable to unlisted. |
| contracts_capacity | Sector projects / company detail | No inferred supplier linkage; source-qualified links needed. |
| briefing | N48 offline briefing | No scratch publication, execution or delivery. |

A02 must provide exact signed scratch generation/digest, canonical IDs and category/consumer routing manifest. A03 should then intercept all real consumer inputs in a single isolated browser context, verify homepage denominator, sector categories, exact ID/detail, search, directory linkage only when independently evidenced, applicable route-specific unavailable states and unlisted separation, replay/duplicate and cross-venue identity. No synthetic FIGI, price or source fact. Search currently excludes grid listings unless priceStatus is not_connected, and does not include unlisted or general listing-coverage as a standalone search source. Directory requires independently valid OpenFIGI reference records; do not inject fictitious instrument identifiers to satisfy a test. No general admission success claim. Contract reviewed, native A02 signed scratch integration still blocked. Keep these changes separate from the release candidate.
