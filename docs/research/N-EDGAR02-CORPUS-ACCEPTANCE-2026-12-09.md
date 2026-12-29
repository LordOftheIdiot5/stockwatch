# N-EDGAR02 retained corpus acceptance checkpoint — 2026-12-09

Pinned input tree: 98b7804ea6a900969dd39977cc8a1e417e4f882c
Adapter blob: 8f9c4effa01eeb765d472b0be0a0982d9f8a8b68
Manifest blob: ff6363fbf6712c340c1d00b40059000513119ecb

Executed the exact fetched adapter's normalizeIssuer function in isolated JavaScript (ES module export replaced with function return solely for isolated execution). Read all 56 issuer documents from the same pinned tree, sorted by CIK, in four batches. Manifest counts reconciled for every document.

| Sorted issuer range (zero-based) | Issuers passed | Observations |
| --- | ---: | ---: |
| 0–13 | 14/14 | 8141 |
| 14–27 | 14/14 | 8602 |
| 28–41 | 14/14 | 9134 |
| 42–55 | 14/14 | 7430 |
| Total | 56/56 | 33307 |

No normalization exceptions. This verifies retained record structure, count, identity, units, dates and expected source URL construction; not independent verification against every original filing, financial comparability, publication rights, data completeness or live provider availability. No new SEC requests, production changes, storage or infrastructure. Eight earlier synthetic cases passed in isolated execution; native node:test, the new corpus pagination/uniqueness test, broader CI and cross-site API acceptance remain pending. Re-run on exact candidate checkout before promotion.

New reproducible local test: node --test tests/shared-edgar.test.mjs tests/shared-edgar-corpus.test.mjs . The corpus test is intentionally fail-closed on missing issuer files, invalid counts or empty input. No schedule or workflow enabled. Next: filing-vintage selection contract (first reported / latest reported / dated cutoff, preserving conflicts and exact lineage), actual consumer integration and CF-M05-compatible publication after acceptance.
