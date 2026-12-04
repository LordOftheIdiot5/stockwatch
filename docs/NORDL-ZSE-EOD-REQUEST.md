# Zagreb Stock Exchange — direct EOD approval request

Reviewed 2026-12-04. Status: written approval not obtained; no acquisition or public quotes activated. No previous ZSE correspondence found in focused mailbox search. No email sent in this release.

Official [Data Vendors terms](https://zse.hr/en/data-vendors/78) specify a no-fee EOD route for data downloaded directly from the exchange website with written approval. General redistribution requires a separate agreement. Confirm exact permitted scope before enabling automated use; do not assume public viewing authorizes extraction. [Market data](https://zse.hr/en/market-data/8) and [Price List](https://zse.hr/en/price-list/36) are discovery sources, not approved feeds. No OTC/APA substitution.

| Listing | ISIN | MIC | Currency |
|---|---|---|---|
| KONČAR ordinary (KOEI) | HRKOEIRA0009 | XZAG | EUR |
| KONČAR D&ST ordinary (KODT) | HRKODTRA0007 | XZAG | EUR |
| KONČAR D&ST preferred (KODT2) | HRKODTPA0009 | XZAG | EUR |

## Proposed request (unsent)

To: vendor@zse.hr

Subject: Written approval for direct website end-of-day data use — Nordl Stockwatch

Hello,

We operate Stockwatch (https://stocks.nordl.dev/), a public financial research and business intelligence website based in Norway. Your Data Vendors page describes a free-of-charge option for end-of-day data downloaded directly from the exchange website, subject to written approval.

We would like written permission to retrieve one completed-session closing or last-trade observation per trading day for KOEI (HRKOEIRA0009), KODT (HRKODTRA0007) and KODT2 (HRKODTPA0009), retain the dated observations for research, and display them with attribution and date on their company pages. We do not intend to sell a raw data feed or offer real-time exchange data. Could you confirm whether automated direct website downloads, public display, internal historical storage, charts and derived analytical indicators are permitted at no fee, and whether a separate agreement is required? Please identify the approved download endpoint, format, session date, closing versus last-trade semantics and any access limits or attribution requirements.

We will not activate the feed before your approval. Thank you.

Best regards,
Nordl Stockwatch

## Activation gates

- Retain written permission and scope; no paid contract without explicit owner approval.
- Validate exact ISIN/MIC/currency and session; no share-class merging, no corporate-action guess, no stale date replacement or fake trades.
- Store only permitted fields; honor retention and display limits. Actual acquisition, source failure, public display and coverage reconciliation required.

## Related US route

Finazon US Equities Basic advertises redistribution and starts at USD 19/month; general terms require written consent unless product purchase explicitly states otherwise. Existing outgoing inquiry found in connected mailbox (subject 'US Equities Basic $19 plan — commercial EOD data and permanent archive rights'). No qualifying reply identified in this focused search. Do not duplicate or purchase. Sources: https://finazon.io/dataset/us_stocks_essential and https://finazon.io/terms.
