# CF01m — D1 production placement preflight (2026-12-07)

This is the next infrastructure stage after #488's isolated archive index pilot. #487 production run 47927358779 created and read back a private verification receipt covering 25 objects, 2,504,071 bytes, 10 created and 15 reused; scanner retention permission_pending. #488 corrected runtime 47928579918 passed (3 new tests plus existing shared pilot), general release pending at planning time.

Proposed dedicated database name: `nordl-private-research-index`. This name is a design proposal, not an existing resource or authorization to create one. Keep the existing news D1 database and operational project databases unchanged.

- First verify actual account inventory via the official read-only GET /accounts/{account_id}/d1/database (https://developers.cloudflare.com/api/resources/d1/subresources/database/methods/list/). One bounded request, no redirect, no SQL, no resource writes. Prefer dedicated read token if already configured; otherwise existing deployment token. No permission expansion. A denial is an explicit blocker, not evidence that the database is absent. Raw account names/UUIDs/token are never logged. Only aggregate count and proposed-name presence.
- If the target is present, verify ownership, intended scope, existing bindings, schema and budget before using it. If absent, decide whether to reuse a suitable private database or provision the dedicated target after actual resource/budget review. Do not choose an unrelated existing database automatically.
- Prior to migration: review candidate schema, back up existing resource if applicable, pin exact private binding, no public route, explicit authorized deployment and isolated replay. R2 remains authoritative; D1 is rebuildable metadata, not a quote warehouse.
- Measure account billing and D1 usage separately. Inventory is not usage verification. Expected receipt index is about 27 logical insert statements per successful daily run at current scope, before indexes, retries or other meters. Actual billing not measured.
- No schedule, new database, Worker, provider request or permission change in this PR. No live D1 query or migration. Existing R2 receipts continue independently.

Record production preflight outcome in CF01 master plan before selecting placement.

## Production result — 2026-12-07 22:05 UTC
#489 merged 8a59ff4; actual 47930094325 returned HTTP 401 permission_denied (no resource creation or SQL). #488 accepted 2/2 and merged 11688b1. Inventory, actual account usage and production placement remain unverified. Operator: create a dedicated Cloudflare account-scoped D1 Read token for the existing account; store only as repository Actions secret CLOUDFLARE_D1_READ_TOKEN, never in chat or Git. Do not replace the existing deployment token or grant D1 Write for this inventory check. Rerun the existing preflight from main once configured. The HTTP 401 does not prove which credential or permission failed.

## Production authorization resolved — 2026-12-07 22:15 UTC
Operator configured CLOUDFLARE_D1_READ_TOKEN. Preflight run 47930094325 attempt 2 verified complete inventory of five databases; proposed dedicated target absent at that check. No SQL or resource creation. Actual account usage remains unverified. #490 merged 13bac7f; production 47932063489 verified 25 reused objects, 2,504,071 bytes and private pointer updated/read back. CF01o rehearses accepted index with actual latest R2 receipt using ephemeral SQLite (Node 24) and existing adapter; no production D1 writes, no vendor query, two bounded private R2 reads, no artifact export. Verify replay, totals, indexed lookup and integrity before database provisioning/migration. User must confirm target creation and separate authorized write path.
