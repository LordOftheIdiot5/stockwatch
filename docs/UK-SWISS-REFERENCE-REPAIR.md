# Official UK and Swiss listing reference repair (2026-12-02)

Ten existing research selections receive source-verified current ISINs from London Stock Exchange instrument pages, SIX SMI constituent records and Roche investor relations. No quotes, price rights, or feed activation inferred. Germany's six reference repairs already merged in #296.

## Roche corporate action
- Retired listing: XSWX:ROG, ISIN CH0012032048; last trading day 2026-03-16.
- Successor: XSWX:ROP, ISIN CH1499059983; first trading day 2026-03-17.
- Issuer confirmed 1:1 conversion, economically equivalent participation certificate, new symbol and security identifier.
- Source: https://www.roche.com/investors/updates/inv-update-2026-03-16 and https://www.roche.com/investors/bonds.
- Exchange confirmation: https://www.six-group.com/en/market-data/indices/switzerland/equity/smi.html.
- The previous research target had no accepted FIGI, dated price, licensed history or fundamental record. Replace that missing-price target, preserving total universe size, but do not reuse retired instrument ID, old FIGI, or synthesize price history. Derived registry/queue must refresh normally. Historical observations, if encountered later, remain instrument-specific and require explicit corporate-action adjustment.

The other nine selections retain their listing IDs and symbols (including existing internal BP/ and RR/ conventions); ISIN+MIC is the next mapping request. Source URLs are stored directly in research-targets.json. Verify actual refreshed listing inventory, no duplicate pairs and no coverage inflation after merge.
