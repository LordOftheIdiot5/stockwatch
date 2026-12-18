# Corporate-action identity reconciliation — review candidate

Owner approved isolated implementation and tests only. Base a2a8e5af873a94fb881befcdde0bd1a2ae6c45ce. Existing PR #57 (b10eb74f5c80201816b5e0c3aa9b34ef02a39fff) is the predecessor implementation; do not merge its stale watchlist wholesale. PR #593 remains frozen.

## Transition contract
Reuse the existing previousTicker, previousIsin, effectiveDate, historyPolicy and corporateActionSource fields from #57. Old CADLR.OL / DK0061412772 and new CDLR.OL / GB00BN49H029 are distinct securities. Effective admission 2026-11-05. Group continuity does not imply identical legal entities or raw price continuity. Preserve old profile and saved-selection resolution; no ownership position transfer inferred.

Source: https://www.euronext.com/en/about/media/euronext-press-releases/cadeler-plc-lists-euronext
Exchange suspension: https://markets.euronext.com/fr/node/14578

## Acceptance gates
- Reconcile current frozen cohort and signed registry, not the obsolete 138-row fixture.
- Verify provider symbol separately before collector changes.
- Preserve historical security keys, prices and ownership; never splice raw prices.
- One group-level company selection, no duplicate active company.
- Regenerate directory only through existing reviewed projection; proof must pass unchanged.
- Verify actual browser routes and saved-selection migration.
- No live source requests, production mutation, merge or deployment.

Rollback: discard isolated review branch; no production changes.
