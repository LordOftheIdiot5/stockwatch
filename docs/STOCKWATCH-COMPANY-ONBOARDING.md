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

## ISIN lookup (listed companies)

Type the ISIN and press **Look up**. The Worker (`worker/onboarding/lookup.js`, route `POST /admin/api/lookup`, sign-in and same-origin required, changes nothing) asks OpenFIGI's mapping API once: one plain job plus up to nine jobs filtered by the MICs usual for the ISIN's country (Sweden: XSTO, FNSE, XNGM, SSME; Norway: XOSL, XOAS, MERK, NOTC; ...). US shares use the Bloomberg listing-market code instead (UW/UQ/UR Nasdaq, UN NYSE, UA NYSE American, UP Arca), because OpenFIGI's MIC filter puts every US share on NYSE.

It fills the name, exchange, ticker, country and an OpenFIGI source link (fields you typed yourself are kept); you choose the sector, check and add. Several listings give a choice, home listing first. Currency trading lines (ESGRBSEK) and Swedish MTF lines next to a main-market listing are dropped. Class shares get the exchange's space (PEABB -> PEAB B) when OpenFIGI's name shows the class; otherwise the form reminds you. Everything stays editable and the normal validation and duplicate checks run on save.

Limits: OpenFIGI without a key allows 25 requests a minute (one per lookup). An optional Worker secret `OPENFIGI_API_KEY` raises that; none is needed. OpenFIGI names are upper-case ASCII, so accents are lost (Grästorp -> Grastorp): fix the name by hand if it matters.

## Suggested companies

`scripts/find_onboarding_suggestions.py` (workflow *Onboarding suggestions*) reads the news Stockwatch already stores, finds company names with a legal-form suffix that are not tracked anywhere (watchlist, the 521 registry, added companies, unlisted cards), and scores them: 1 per article where a tracked company is named too, 0.3 when the article only came through a tracked company's feed or a name collision. Each name is matched to exactly one ACTIVE legal entity in GLEIF; GLEIF's ISINs are checked with OpenFIGI so only shares count. Results go to `data/onboarding-suggestions.json` (published on the site; earlier answers cached for 30 days, at most 25 new lookups a run).

The admin shows them under **Suggested companies**: *Use* fills the form (listed: ISIN + Look up; no shares found: GLEIF name, country, register number, GLEIF link), *Dismiss* hides one on that browser. Names GLEIF cannot match exactly, or whose headline shows an exchange ticker GLEIF does not know, are marked "Identity not certain" and cannot be used directly. Nothing is ever admitted automatically: the owner checks and adds each company.

The workflow runs on demand; a daily start goes in `ops/scheduler/jobs.json` once the owner approves it.

## How an added company reaches the website

1. You add (and enable) a company at https://stocks-admin.nordl.dev/admin. It appears at once in `/api/registry`.
2. The next scan run (hourly on weekdays, 09:05 and 15:05 UTC at weekends) starts with
   `scripts/sync_onboarding_registry.py --commit`, which copies enabled companies into the site's own lists:
   - listed: a row in `watchlist.json` (ticker with the venue suffix, e.g. `LMGAB.ST`, `ESGR-B.ST`), marked
     `"onboarding": "<registry id>"`. Venues without an approved price source (Euronext NOTC, NGM) get a row
     without prices (`priceSource: not yet approved`);
   - unlisted: an entry in `data/unlisted-news-reviewed-n41.json`; the unlisted page shows a plain card until an
     editorial one is written.
   A company the site already tracks (same ticker, ISIN or name) is linked in `data/onboarding-registry.json`
   instead of copied. Pausing a company removes only the rows the sync created.
3. The same scan then builds prices, news, the stock lists, search and company pages from those lists.

## Rollback

- **Instant:** set `ONBOARDING_ENABLED=0` and redeploy. All onboarding routes answer 404, and the existing news, catalog and health routes are unaffected.
- **Data:** D1 Time Travel can restore any point in the last 30 days (`npx wrangler d1 time-travel restore stockwatch-research --timestamp <before step 2>`), or restore the step 1 export.
- **Schema:** the 0005 tables are additive. `onboarding_*` tables can be dropped without touching `news_items` or other tables.
