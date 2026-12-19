# SEC filing history full-corpus receipt — 2026-12-10

Scope: retained US GAAP SEC snapshots at exact source head `bf34c12dbe00b8f71c7b126563ee9978a1722a74`; no new upstream data. Executed exact committed normalizeIssuer and summarizeFilingHistory source in isolated JavaScript (ES module export removed solely to load functions), four disjoint manifest ranges of 14 issuers because connector call limits prevent a single batch. All 56 issuer snapshots normalized without exception and counts matched each manifest entry. Repeated dates are exact issuer/concept/unit/start/end groups, not independent companies or findings of accounting error.

| Manifest range (zero-based, end exclusive) | Issuers | Observations | Groups | Single day | Multiple days | Consistent | Different | Same-day conflict |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 0–14 | 14 | 9325 | 4571 | 1740 | 2831 | 2668 | 163 | 0 |
| 14–28 | 14 | 7427 | 3743 | 1413 | 2330 | 2194 | 136 | 0 |
| 28–42 | 14 | 7714 | 3808 | 1375 | 2433 | 2370 | 63 | 0 |
| 42–56 | 14 | 8841 | 4319 | 1649 | 2670 | 2531 | 139 | 0 |
| Total | 56 | 33307 | 16441 | 6177 | 10264 | 9763 | 501 | 0 |

95.12% of multi-day groups consistent, 4.88% different; not proof of accounting errors, formal restatements, wrongdoing or scope continuity.

Historical filing-date cutoff 2024-12-31: 56 issuer snapshots processed, 21069 observations, 10877 groups, 4641 single day, 6236 multiple days, 6002 consistent, 234 different, zero same-day conflicts. Historical cutoff does not establish historical ingestion or point-in-time system availability.

Source: https://github.com/LordOfTheIdiot5/stockwatch/tree/bf34c12dbe00b8f71c7b126563ee9978a1722a74/data/sec-companyfacts ; https://github.com/LordOfTheIdiot5/stockwatch/blob/bf34c12dbe00b8f71c7b126563ee9978a1722a74/scripts/shared-edgar.mjs ; https://github.com/LordOfTheIdiot5/stockwatch/blob/bf34c12dbe00b8f71c7b126563ee9978a1722a74/scripts/shared-sec-filing-history.mjs

Prior workflow https://github.com/LordOfTheIdiot5/stockwatch/actions/runs/48439153064 passed; job 148785870796 did not explicitly invoke the shared SEC tests (workflow source inspected and logs searched for new test names). This change adds a native corpus test with independently calculated groups, and connects existing shared research JS tests to the existing release workflow. Native new-head CI, independent engineering audit and accounting mapping review remain outstanding. No publication, merge, scheduling changes, provider activation or infrastructure spending.
