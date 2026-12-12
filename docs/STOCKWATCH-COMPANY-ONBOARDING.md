# Stockwatch company onboarding: switch-on runbook

Code: `worker/onboarding/` in the `stockwatch-research-api` Worker. Ships **off**: with `ONBOARDING_ENABLED` not `"1"` every onboarding route answers 404 and nothing is read or written.

## What it does

| Part | Where | Who can use it |
|---|---|---|
| Admin page: add a company, duplicate check against the frozen 521 baseline, **Add & enable**, pause, approve sources per capability, change log | `https://stocks-admin.nordl.dev/admin` | Only you, after Cloudflare Access sign-in. The Worker verifies the Access token itself (signature, audience, issuer, expiry, email list) |
| Collector API: due work per capability, claim (30-minute lease), results | `/api/onboarding/work`, `/claim`, `/receipts` | Existing GitHub collectors with `COLLECTOR_TOKEN` |
| Public signed registry of added companies | `/api/registry`, `/api/registry/public-key` | Anyone (A03, the site). Ed25519 signature over canonical JSON |

Rules ported from the accepted A02 candidate `99ccdd0`:
- **Identity:** `listing:MIC:SYMBOL`, `security:ISIN` and `entity:CC:REGNO` IDs, with an ISIN checksum.
- **Duplicates:** the same exchange and ticker, or the same ISIN, blocks the add. Similar names must be confirmed one by one.
- **Research tasks:** 13 per company. Unlisted companies get no market-data tasks. Price history, news, financials, corporate actions and dividends start with a backfill, then refresh on a fixed cadence.
- **Writes:** each change is one atomic generation, guarded by the expected generation plus a transaction ID. Stale writes are refused and retries are idempotent.
- **Collection:** nothing is collected for a capability until you approve a source and confirm you have the rights to collect and keep its data.
- **Baseline:** the 521 baseline (`database/0006`, generated from the pinned blobs `a5da83c` and `ac6eb34`) is never modified. Unknown values stay null.

Tests: `node --test tests/test_onboarding_worker.mjs` (Node 22+). They run the real migrations 0001–0006 on SQLite.

## Switch-on (each step needs the owner's OK)

1. **Backup** the database to a folder outside the repository:
   `npx wrangler d1 export stockwatch-research --remote --output <backup-dir>/stockwatch-research-<date>.sql`
2. **Schema.** Apply exactly the two new files. Production `d1_migrations` records only 0004, so do not use `migrations apply`:
   `npx wrangler d1 execute stockwatch-research --remote --file database/0005_company_onboarding.sql`
   `npx wrangler d1 execute stockwatch-research --remote --file database/0006_onboarding_baseline.sql`
   Check: `SELECT count(*) FROM onboarding_baseline` returns 521, and `SELECT generation FROM onboarding_state` returns 0.
3. **Login.** In Cloudflare Zero Trust → Access → Applications, add a *Self-hosted* app for `stocks-admin.nordl.dev` with an *Allow* policy on your email, the same as *Nordl Sentinel Private*. Copy its **Application Audience (AUD) tag**.
4. **Worker settings:**
   - Custom domain `stocks-admin.nordl.dev`.
   - Vars: `ACCESS_TEAM_DOMAIN=damp-flower-1199.cloudflareaccess.com`, `ACCESS_AUD=<tag>`, `ADMIN_EMAILS=<you>`.
   - Secrets: `COLLECTOR_TOKEN` (random, 40+ characters) and `REGISTRY_SIGNING_KEY`. Create the key with `node scripts/onboarding_signing_key.mjs <file outside repo>`, run `wrangler secret put REGISTRY_SIGNING_KEY < file`, then delete the file.
5. **Deploy** with `ONBOARDING_ENABLED=0` and check that the news API still works. Then set `ONBOARDING_ENABLED=1`.
6. **Verify:**
   - Opening `/admin` asks you to sign in, then shows 521 baseline companies.
   - `/api/registry` returns a signed payload with `baseline.count = 521` and `added = []`.
   - Requests to `workers.dev/admin` without Access are refused with 403.
7. **Collectors:** when a source is approved, its existing GitHub collector calls `work`, then `claim`, then `receipts` with `COLLECTOR_TOKEN`. Each collector is wired separately, and its schedule goes in `nordl-scheduler` (no new Cloudflare cron).

## Rollback

- **Instant:** set `ONBOARDING_ENABLED=0` and redeploy. All onboarding routes answer 404, and the existing news, catalog and health routes are unaffected.
- **Data:** D1 Time Travel can restore any point in the last 30 days (`npx wrangler d1 time-travel restore stockwatch-research --timestamp <before step 2>`), or restore the step 1 export.
- **Schema:** the 0005 tables are additive. `onboarding_*` tables can be dropped without touching `news_items` or other tables.
