# CF-M04 — D1 schema compatibility candidate

Depends on #510 at 58ebafcbe78f8669049443bf75630a48dd225f7d (isolated R2/D1 acceptance). This branch is review-only; it does not edit the existing canary, execute a remote migration or grant production authorization.

## Verified baseline

- Existing canary blob: 006cf828af608e002bad9ac833789ba87cff43f6.
- Existing legacy schema blob: 71e5b39cca2d6aedeb0831d866aa2724e14f6764.
- Proposed fixture schema blob: 8b69b37b7981459c9443107dad24b0cabfb55eb2.
- New guard blob: df559ec18215dd097bebaaa4a3f21913b7209396.
- Guard test blob: 156086d15cecac0c65e4be93d06473a856733e34.
- Integration generator blob: 5a128a83587f220861c7644a519480a79a9debd2.
- Integration test blob: 8e8a30eb9ce4ee1d07641d9bbbabf89561982343.

Exact files reconstructed locally and Git blob hashes checked. Python local SQLite: 12/12 schema guard tests and 6/6 integration tests passed; the integration executes the exact-base patched existing canary's real resolve/execute/index/readback functions with synthetic receipt data, stubbed inventory classification, local SQLite and no network. No GitHub Actions runner requested. Run:
```sh
python -B deploy/cloudflare-migration/test_schema_guard.py
python -B deploy/cloudflare-migration/test_canary_schema_integration.py
```

## Compatibility

Accept only exact legacy (four application schema objects) or exact expanded (six application schema objects) schema fingerprint. Preserve the existing query's SQLite/Cloudflare internal namespace exclusions. Normalize formatting outside quoted literals, preserve literal case/spacing, reject unexpected objects, partial expansion, modified constraints and changes between existing schema checks. Existing authorized initial legacy creation behavior remains; no expanded schema creation by canary. Receipt indexing and repeat readback behavior unchanged in both local fixture states, with zero repeat writes. Candidate source generator emits to stdout only and refuses if exact base blob changes. Do not redirect output over original input.

## Remaining production gates

Reconcile stacked PRs #509/#510 and this candidate, verify actual current main and accepted test heads. Review and apply the exact-base integration change as a separate accepted code release; run existing complete canary regressions and confirm actual D1 metadata normalization on the current legacy database, before any schema transition. Stage only separately authorized additive migration during exclusive maintenance; preserve and verify legacy rows and schema, review database target and billing, then check expanded schema and existing daily receipt workflow. No remote DDL in this branch. Current-version pointer, observation-level query/retrieval, source freshness and monotonic revision promotion remain separate work. The tested version index indexes dataset versions, not individual observation rows. No production cutover or removal of existing GitHub schedules.
