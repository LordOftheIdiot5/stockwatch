# CF-M03 / CF-M04 consolidated review release

This candidate copies the 28 exact accepted source/test/document blobs from the final stacked head, without changing production scripts, data, Worker configuration, database schema or schedule. Three branch-specific acceptance workflow definitions are replaced with a single bounded PR-only offline workflow. No provider request in the consolidated test; genuine-response parity already verified at #509. Existing individual PRs remain open pending owner review; this candidate is an alternative single release, not four additional merges.

| Component | Original PR | Accepted head | Evidence |
|---|---|---|---|
| Official collector | #509 | 998ce8c94f3df32982c13cf6a2993b33d18b064d | https://github.com/LordOfTheIdiot5/stockwatch/actions/runs/48089954783 |
| R2/D1 version index | #510 | 58ebafcbe78f8669049443bf75630a48dd225f7d | https://github.com/LordOfTheIdiot5/stockwatch/actions/runs/48113454030 |
| Schema guard and canary rehearsal | #511 | 3f53bd174bfa7b8dc98e8e7056ac834a19b2c54f | D1-SCHEMA-TRANSITION.md (local tests) |
| Current pointer and historical retrieval | #512 | 1c05d804e2b3105eedfda92a49ff29b5283e8fdb | https://github.com/LordOfTheIdiot5/stockwatch/actions/runs/48134887271 |

Pinned main for reconciliation: 283e093227850476c8bba411edc83a205857bec8. Main is five commits newer than original merge base d7333c88cdb11aa2f714624527fb0a02929fd2f3; 43 changed data paths, zero overlapping candidate paths. Existing Python port collector, canary and legacy schema blobs unchanged. The published port projection blob changed from 64ae2a43f99e4b715c50245f1637909e0386c6e1 to 08ab03135443cba05e7e501efb03c00e7ecc3f92; exact series content excluding observedAt and notice preserved (225 observations, 15 geographies). Fresh lastSuccessAt 2026-12-08T16:02:25Z. No live cloud budget or binding evidence.

## Production prerequisites (not authorized by this release)

- Owner acceptance of consolidated exact head, reconcile later main drift. Keep prior branches for evidence; do not merge both the consolidated release and stack.
- Apply exact-base canary guard in separate tested release and verify actual legacy remote metadata. The current generator is not the applied runtime patch. Explicitly approve additive migration and maintenance window, preserve existing schema/rows and readback. No DDL here.
- Inventory actual existing authorized Worker, R2/D1 target, bindings and private access. Fresh billing headroom, single writer, current-year rollover (currently hardcoded 2026), live source freshness/approval policy, rollback and old-version discovery. A historical retrieval by digest does not list versions.
- Test remote storage canary with explicit object digest and bounded budget; establish private read path and stable public projection contract. Synthetic fixtures are not production authentication. Preserve prior source archive and existing workflows until parity and owner-approved switch.
- Separate controlled Stockwatch monitoring trial; Nasdaq remains paused; no restart or shadow activation here.

This is not a production deployment or handover. Historical docs describe earlier checkpoints and their limitations; this consolidated record supersedes prior review ordering, not production gates.
