# Corporate-action company-selection contract

Status: Stockwatch review implementation; Nordl One consumer integration deferred until dynamic company widgets exist.

## Consumer rules

Use the reviewed company-directory-v1.json projection as the company catalogue. Index active company IDs first. Resolve selectionAliases only for company selection and saved company-widget restoration. Reject ambiguous aliases, aliases colliding with active IDs, and unknown IDs; preserve unresolved saved settings for review. Never infer aliases from names or ticker similarity.

For Cadeler, CADLR.OL resolves to CDLR.OL for company selection. Current quotes must use CDLR.OL and GB00BN49H029. Historical security metadata identifies CADLR.OL and DK0061412772 separately. Never substitute predecessor prices, FIGIs, ownership records or price history for successor data.

Preserve dashboard names, widget positions, chart styles, preferences and unrelated options. Resolve on read; no bulk account database rewrite. Persist a migrated selection only through the normal validated save operation. Do not change historical-security widgets into active-company widgets.

## Acceptance

- Old company selection resolves to one active company; no duplicate catalogue entries.
- Unknown or ambiguous selection is unavailable, not silently replaced.
- Current quote unavailable if only predecessor data exists.
- Historical charts retain original security identity.
- Company totals follow the signed registry generation, not a hard-coded number.
- Existing account layouts remain unchanged except an explicitly saved company selection.
- No new collector, database or schedule is required.

The current deployed Nordl One static widget catalogue does not yet implement individual company selections. Apply this contract when that feature is built; do not patch the running account Worker solely for this transition.
