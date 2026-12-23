# Connected intelligence roadmap — 2026-11-17

Goal: explain economic dependencies behind equity price movements. Stockwatch = research UX; energy.nordl.dev = energy research UX; Leivro = shared commercial catalog, products and licensed API. One source registry, normalized observations, instrument IDs, timestamps, rights and versioned provenance. No duplicate keys/collectors; cross-site consumption must be tested. Public UI cannot expose restricted R2 data.

## Delivery sequence
1. Compact homepage, source-linked stocks needing attention, company attention card, energy and Nvidia pilot links (this PR). Review prompt, not causal claim. 72h news window, four-calendar-day price window; issuer-linked vs headline mention distinct; no direction inferred for CEO appointments/resignations, no immediate push yet.
2. Full visual and functional audit of index, terminal, stocks, company, news, calendar, compare, spreads, shipping, commodities, shorts, intelligence, directory, research, price-history, health, welcome; desktop/mobile/light/dark, navigation, load and source labels. Existing JS shared shell; not all pages browser-audited here.
3. Merge validated economic-driver profiles and chart navigation using current main and resolve overlaps. Expand demand/input/dependency/risk model and company evidence, event types, deduplication and event lifecycle. Source authority, published vs observed timestamps, freshness, confidence, follow-up corrections. Alerts on next successful scan, no real-time claim; evaluate background cadence and costs.
4. NVIDIA pilot: SEC submissions and XBRL companyfacts (CIK 0001045810), official investor releases and filings RSS, no US price feed until authorized. Identity separate from existing 138 scanner listings; validate Nasdaq reference, filings and issuer evidence before enabling listing. Sources https://www.sec.gov/about/developer-resources and https://investor.nvidia.com/investor-resources/rss/default.aspx . Connect AI capex, data centers, power, chip manufacturing, memory, export controls; no invented exposure.
5. Data expansion: Eurostat official statistics API for industrial output and trade, national vehicle registrations, EIA electricity/energy data using current credentials, USGS mineral statistics, UN Comtrade following access approval, shipping class-specific rates only with rights. Review reuse terms per series, source-specific geography and frequency. Energy site data inventory and API delivery contract; do not assume all series reusable. Source links https://ec.europa.eu/eurostat/web/user-guides/data-browser/api-data-access/api-introduction and https://www.eia.gov/opendata/ .
6. Leivro commercial data catalog: dataset rights, license scope, examples, versioned access, authentication, no resale without rights. Proprietary analysis subject to upstream derivative-use restrictions.

## Reliability priority from cross-site review
- Ensure useful static HTML before JS, bounded fetch times, explicit empty/error states, meaningful source and observation timestamps, distinct scan publication time. Start with overview; audit all other pages and actual crawler/browser responses before declaring fixes site-wide. Future: generated last-known-good HTML with dates from validated snapshot pipeline, no invented values.
- Energy V90 already contains a versioned seven-dataset export allowlist and documented local API. Inventory and consume those sources with attribution; do not expose mixed price/news/restricted datasets commercially. Preserve hydro methodology and simplify the top-level view; verify actual production rendering before making broader changes.
- A/B: candidate validation, session dates, rolling references, walk-forward 2σ episode counts (licensed histories only), then cost-aware out-of-sample simulations and formal stability/rights review. Keep source-date and scan-date distinct.

- Price reliability: record per-leg source-bar health; compare existing provider range responses in bounded diagnostic; maintain separate date-verified indicator history. Provider outage/invalid bar must remain visible. Independently authorized Euronext and Nasdaq feed adapters and session-calendar verification are required before claiming reliable dual-source production coverage.

## Operational freshness gate
After-close recovery scan 22:20 UTC on weekdays; existing hourly daytime schedule unchanged. Data health separates transport success from actual close/volume observation coverage. 90% comparable equity coverage is an operational target, not market-data certification. GitHub warning on degraded coverage; news collection/deploy continues. Telegram price alerts suppressed when comparable sample below ten or quote date/volume fails. Not a substitute for exchange-specific calendars or licensed independent sources. GitHub schedules may be delayed; actual provider remains degraded until proven otherwise.

- Investigate missing daily bars with a bounded same-provider exact-session request (regular-session 1d, no pre/post). Opt-in recovery disabled by default pending live diagnostic and source-use review. Accept only complete positive OHLCV, exact timestamp, symbol, currency, exchange, timezone and granularity. Do not use metadata last price as official close, do not retry authorization/rate-limit failures, or claim freshness without validation. Max 12 recovery attempts across scanner and context per process; not broad independent coverage.

- Exact-day diagnostic 2026-11-17: four of four samples returned valid daily close/volume but strict merger rejected all. Diagnose precise validation status. Daily bar session key is exchange-local date; allow different timestamps only on that same unique local session with matching identity/currency/exchange/granularity and complete consistent OHLCV, retain original timestamp. Stop opt-in recovery on HTTP 401/403/429. Still disabled until validated and reviewed; no claim of full coverage or independent source.

- Live exact-day test 43987116580: all four samples accepted after exchange-local session matching. Consolidate the tested exchange schema audit (107,417 Oslo rows, eight populated MMT fields). Next diagnostic compares explicit one-year date bounds as a potential primary request format; no extra quote values logged. Do not activate full-watchlist fallback before testing request efficiency, usage permissions and source coverage. Existing opt-in recovery cap remains twelve attempts and stops on auth/rate-limit errors.

## Free official data expansion
Initial bounded collectors: Eurostat manufacturing production (2021=100, SCA), Statistics Norway 07095, SODIR field register and field owner history, NVIDIA SEC companyfacts (requires declared contact UA variable), USGS MCS 2026 child inventory and keyless Comtrade preview test (no original records stored). Daily existing official workflow, per-source status and preserved last-known-good observations. No paid feeds. Next: production-by-field after verifying profile dimensions and units, mineral CSV contents after schema/rights check, SEC submissions/events, further EU trade and SSB vehicle/aquaculture tables, dashboard ingestion and shared Energy/Leivro catalog. Do not call unpopulated collectors operational.

## Nordic official source coverage
Added central bank policy/lending/reference FX series, national production tables (SCB TAB4894, Statistics Finland 14mh, Denmark IPOP21), World Bank manufacturing value added and additional FRED US macro series. Existing NVE/MET collection is owned by Energy Nordl; retain shared data links rather than new duplicate collectors. IMF link only pending commercial permission; UN Comtrade preview only. Source-level failures remain explicit. USGS parent/known child metadata discovery corrected; raw mineral observations still require verified file schema. SEC contact variable remains mandatory until actual contact is supplied. No paid sources.

- SEC contact configured and manual test 43990731467 returned 660 NVIDIA filing facts; World Bank manufacturing 140 observations. Sweden request changed to published PxWeb v2 host and top(24) selector; Denmark uses documented TABLEINFO POST and JSONSTAT, handling legacy wrapper. USGS 2026 salient-statistics child is independently listed public domain, bounded CSV ingestion preserves all strings/units/flags and hashes; no inferred values. Pending revised live validation. Previous ECB lending success 69 records, later timeout; preserve last successful dataset in production. Record HTTP status for debugging without exposing URLs containing secrets.


## 2026-11-20 — Price coverage first; real-time remains the long-term goal
User-approved priorities: accurate prices for every existing listing (500-listing baseline) before expanding the main research universe. Provide real-time prices wherever a reliable authorized source permits them; otherwise explicitly labeled 5/15-minute delayed, other delayed, completed-session closing prices, or last known valid observation with the actual date/time and source. Never call retained prices live or substitute another share class, venue or currency. No new paid commitments without approval. Aim for 500/500 useful company profiles, then expand. For each source separately verify access, internal retention, public display, derived analytics and commercial/API redistribution rights; keep non-public evidence in private R2. No invented prices. Track coverage by unique listing and differentiate reported transaction observations from actual official session closes.

| Version | Objective / acceptance |
| --- | --- |
| V89h.3 | Exact ESMA revision archive; merged PR 149, private R2 live readback pending |
| V89j.1 | Price diagnostics; merged PR 151; verify next actual scanner outcome |
| V89j.2 | Official open-licensed TWSE prices and global market expansion; PR 150 live schema currently failing; separate pilot, not a substitute for existing European listings |
| V89j.3 | Direct European delayed transactions; PR 152 matched 16/16 exact Oslo targets, 29,573 observations on Nov 19 from 104,329 rows; final CI, trade corrections/session/rights gates pending |
| V89j.4 | Nasdaq Nordic discovery and multi-source recovery; prioritize 270 missing Nordic listings, then remaining Euronext and other venues; exact ISIN/MIC evidence |
| V89j.5 | Permanent authorized daily price archive; immutable source-date receipts, full readback, corrections, D1 query layer; no resale unless allowed |
| V90 | Unified company profiles; 500 useful profiles with explicit gaps, prices, news, identities, fundamentals and exposures |
| V91 | A/B switching and historical anomaly intelligence; costs and matched-session evidence |
| V92 | Shipping, freight, minerals and commodity exposures |
| V93 | Company supply/customer/ownership relationship graph and source-backed economic dependencies |
| V94 | Commercial datasets and API, rights allowlist and provenance |
| V95 | Full production, accessibility, mobile/desktop and design audit |
| V96 | Pattern intelligence, point-in-time data and out-of-sample backtests; avoid causal or performance claims without evidence |

Real-time capability should remain an independent optional adapter tier and not block delayed/EOD release. European IFRS pilot PR 148 merged: 101 candidates across 12 Norwegian reports, consolidation/amendments/retention unresolved. SEC insider and 13F private R2 readbacks passed; 3,442 insider rows and 19,523 institutional candidates; historical matches/rights remain separate. Coverage baseline 152/500 dated observations, 348 missing (270 Nasdaq Nordic, 62 Euronext, 16 other). Track missing unique securities and overlapping reference listings separately; no counting a trade-match probe as public price coverage.

### V89j.6 — unified listing onboarding
Every existing or newly added listing must automatically enter the same enrichment workflow. The input remains an exact listing ID from the watchlist, target registry or instrument registry; additions must not create duplicate primary listing identities. Generate data/listing-enrichment-queue-v1.json in the existing scan audit, covering identity, price, history, news, financials, sector, description and sector metrics. This first phase generates tasks, not new network calls or grants. Next implement a bounded adapter dispatcher, retry/checkpoint status, issuer-level deduplication, authorized data collection and readback; support existing 500 before expanding. Live prices optional, 15-minute delay or dated close acceptable; preserve last known prices. Taiwan collector PR 150 and Euronext condition audit PR 154 merged; Nasdaq PR 153 live connection timed out. Keep new paid commitments disabled. Nasdaq documents both minute-file and individual instrument daily CSV options at https://www.nasdaq.com/market-regulation/nordic/mifid-ii ; commercial rights require separate review.

### 2026-11-20 — V89j.8 price acquisition decision gate
Price-first acceptance is **actual authorized public dated EOD/15-minute data** in data/licensed-price-coverage.json, with exact listing, MIC, currency, effective observation date, history rights, display rights and a traced provider agreement; no more source-probe PRs count as increasing coverage. Current verified publication 152/500, missing 348. PR 159 merged after 53/62 Euronext pending reference listings matched transaction reports; PR 160 merged after Cboe reference file matched 244/270 missing Nordic listings. Those are NOT publication grants and none of the additional 297 names may be counted as published. Outstanding 51 missing require other routes or identity fixes.

Preferred procurement and operational evaluation:
1. Cboe Europe EOD: explicitly confirm delivery route, price and legal distinction between EOD redistribution fee exemption and download access/internal retention/API usage; alternative-venue transaction is not a Nordic primary close.
2. EODData commercial daily feed: requests quote for coverage of all 500 exact exchange listings with public chart/website display and private archival rights, delivery via HTTPS/FTP, batch CSV, corrections, currency and corporate action handling. Published site states commercial licence mandatory and prices depend on exchanges.
3. Nasdaq Nordic EOD files: official exchange-native reference, OHLC/trades and volume over HTTPS; ask for small public-hosted website quote and after-midnight options. Published Nordic pre-midnight redistribution fees may be substantial and do not equal our actual quotation; avoid assuming free.
4. EODHD licensed API: confirm that specific commercial website redistribution + indefinite archived history are permitted, not just developer API access; trial only if approved.
Evidence: https://www.eoddata.com/products/DataFeed.aspx ; https://www.nasdaq.com/products/data/nordic-baltic/nordic-end-of-day-reports ; https://www.nasdaq.com/docs/Nasdaq_European_Exchange_Market_Data_Price_List_April_2026 .

Three supplier inquiries prepared as **unsent Gmail drafts** (Nasdaq, Cboe, EODHD), so no commitment or external outreach has occurred. Do not spend until supplier confirms list coverage and full rights in writing. Next implementation after supplier validation: import at least two actual dated closes for a test subset using the existing reviewed CSV manifest, verify UI and archive checks, then batch-enable remaining 348; old prices retain source date. Freeze new feature work that doesn't increase quote coverage, except critical reliability fixes.

## V89j.8 — Direct-from-exchange price release decision (20 November 2026)

This release is measured **only** by newly published, source-dated, authorized prices; never by instrument matches or downloaded trade counts. Current baseline: 152/500 (348 missing). Do not start more discovery-only PRs.

**Route A — Nasdaq Nordic (270 missing):** Use Nasdaq's official MiFID II 15-minute delayed Nordic Equity post-trade CSV files or the documented per-instrument current-day Trades CSV from the Nasdaq Nordic shares service. The existing CI minute-file collector times out; implement/test the alternative individual-instrument route rather than blindly retrying it. Match exact exchange and FIGI/ISIN before joining prices, process cancellation/correction/auction flags, and show source date and 'Nasdaq delayed 15 min / last eligible transaction', not an official exchange close unless validated. Nasdaq April 2026 Delayed Data policy states no redistribution fee for a website that does not directly charge for access, but requires a Global Data Agreement for commercial/value-added distribution and appropriate delay labelling. Do not assume private permanent archive or paid historical resale rights. Source: https://www.nasdaq.com/docs/Nasdaq_European_Data_Policies_April_2026 and https://www.nasdaq.com/market-regulation/nordic/mifid-ii.

**Route B — Euronext (62 missing):** The direct official previous-trading-day file collector has matched 53 securities among 62 missing listings, including 44/45 Oslo, 4/4 Amsterdam, 5/5 Paris; source rows are trade transactions, not official closing auction prices. Build the real source-dated quote staging/normalization (corrections, venue-specific conditions and trading sessions), then enable public observations after rights confirmation. The Euronext delayed file terms explicitly require an agreement when distribution commercially benefits the publisher even without a general access fee. Source: https://marketdata.euronext.com/data-reporting-service/trades-file.

**Route C — other 16 missing:** Identify their primary MIC and use venue-specific direct delayed/EOD data where feasible; otherwise a single licensed business feed. Cboe matched 244/270 Nordic missing instruments as reference candidates but Cboe is not necessarily the primary venue, and its free regulatory download portal explicitly prohibits commercial use; a standalone Cboe EOD delivery arrangement must be supported by separate appropriate access rights.

**Cost fallback, not default:** Nasdaq publicly lists Nordic Equity End-of-Day Enterprise files at €986/month, Nordic Equity WAPI at €1,260/month **plus display/non-display usage fees**, based on 2026 lists; neither is approved for purchase. EODData's commercial website feeds are exchange-priced and must be quoted with all four Nordic markets and rights for public display and indefinite internal retention. A consumer API subscription alone is not enough. Source: https://www.nasdaq.com/docs/data/Nasdaq_European_Other_Markets_Data_Products_Price_List_September_2026_Redline and https://www.eoddata.com/products/DataFeed.aspx.

**Release order:** (1) get a working raw official per-instrument Nasdaq download and normalized source observation with test evidence; (2) use the existing Euronext matched reports to produce actual source-dated values and evidence-backed quality labels; (3) review and record public display and historical retention rights *per source*; (4) publish a small real multi-session sample in Stockwatch and verify UI; (5) batch-enable verified listings and measure the increase from 152/500. Keep commercial dataset resale under a separate rights flag. If the allowed direct data route fails, stop building alternate probes and move to a commercial feed quotation with coverage and rights in writing.

### V89k — 20 Nov 2026 live Euronext numeric price stage (merged #163)
- Live direct Euronext post-trade source: **50/62** previously unpriced exchange listings yield an actual in-memory, dated last eligible central-order-book transaction price: Oslo 44, Amsterdam 3, Paris 3. Exact eligible 54, 53 had transaction observations previously; one Amsterdam and two Paris instruments were quarantined by unfamiliar flags. Do not claim an official primary-market closing price or historical series.
- Script scripts/euronext_price_stage.py rejects non-ordinary MMT tuples, corrections, conflicting IDs, malformed prices, mixed currencies and ambiguous latest timestamps. Eight regression tests and complete research release suite passed. It never writes quotes to Git, CI artifacts, R2 or D1; only aggregate counts, SHA-256 of sources and explicit publication/retention false flags are logged.
- Price coverage of **152/500** is unchanged. This is usable source observation extraction, not source license approval. Euronext delayed terms: https://marketdata.euronext.com/data-reporting-service/trades-file — right to Use freely except distribution; an agreement is necessary if distribution commercially benefits Stockwatch. Private retention must follow the R2 review gate; public publication must follow the display grant; commercial dataset resale is a separate permission.
- Next: configure a legally reviewed internal retention scope for Euronext and capture two successive completed sessions in private R2; establish separately public website display permission, then add a properly labelled last-eligible-trade importer (never call this exchange's official daily close). Do not promote sources to public based merely on a successful technical parse.
- Cboe is replacing its legacy delayed download with a new delayed transparency feed; migration parallel-run ends **27 November 2026** (official notice: https://www.cboe.com/europe/equities/notices/182428/release_notes/). Legacy website files may prohibit commercial use independently of the EOD distribution exemption. Check new file source and terms before wiring it to any public price pipeline.


## Market Event + Ownership Intelligence and My Companies extension — 2026-12-18

This extends the existing connected-intelligence architecture; it does not create a second collector, source registry, company directory, or dashboard persistence service. Existing public/private rights boundaries remain mandatory. This section is a design/implementation plan, not a claim of shipped functionality.

### A. Market Event Engine (extend existing scanner)

Current foundation: `.github/workflows/scan.yml`, `scripts/sources.py`, `scripts/scan.py`, `scripts/news_quality.py`, existing issuer-code matching, event scoring, deduplication, archives and alerting. Existing NewsWeb and MFN collection limits and schedules remain unchanged until separately approved.

Add deterministic structured event types on the existing disclosure/news records:
- `major_holder_exit`, `major_holder_increase`, `block_sale`, `accelerated_bookbuild`, `placement`, `rights_issue`, `buyback`;
- `pdmr_trade`, `pdmr_associated_entity_trade`, `insider_notification_correction`;
- `bond_at1`, `bond_t2`, `bond_senior`, `capital_adequacy_update`;
- `analyst_rating_revision`, `analyst_target_revision`, `profit_warning`, `guidance_change`, `takeover`, `trading_halt`, `disclosure_correction`.

Each event must retain raw source ID/URL, source, source issuer code, canonical issuer ID, raw headline/body reference, raw timestamp and timezone, normalized UTC timestamp, exchange-local timestamp, observed/scan timestamp, event date, event type, confidence, source authority, correction relationship, and rights/retention flags. Never overwrite the original announcement when corrected; link versions using `corrects_event_id` / `supersedes_event_id`.

Lifecycle: `observed -> identity_matched -> classified -> corroborated -> updated/corrected -> closed`. Keep source authority separate from event materiality. A classifier must not infer seller, buyer, allocation, beneficial ownership, inside-information possession, motive, or misconduct from matching date/price/venue alone.

### B. Exchange session context

Normalize source timestamps without losing originals. Join to a versioned exchange calendar and classify event timing as pre-market, continuous session, closing auction, post-close, pre-open, opening auction, or market holiday. Display next scheduled trading opportunity where calendar data is verified. Keep placement price distinct from exchange OHLC and distinguish announcement time from transaction execution, allocation, settlement and PDMR notification times.

### C. Ownership Intelligence (new normalized model using existing identity architecture)

Ownership observations require canonical issuer ID; holder legal-entity ID plus LEI/org number when available; holder name and aliases; relationship type (direct, indirect, nominee/custodian, beneficial, associated person/entity, unknown); shares; percentage; share class/ISIN; as-of date; publication date; source and source URL; confidence; rights; and explicit unknown/null states. Do not promote a registered nominee position to beneficial ownership without evidence.

Derived measures: top-1/top-5/top-10 concentration; holder concentration changes between dated snapshots; stake divided by comparable average daily volume; turnover/float metrics only when denominator, period, share class and source are compatible. Structural concentration/liquidity risk is not a prediction that an owner will sell.

### D. Instabank historical acceptance fixture

Use only public, rights-cleared evidence. Test cases include the 16 Dec 2026 Kistefos contemplated secondary block sale, 17 Dec completed sale, 16 Nov 2026 Tier 2 headline correction, and 17 Dec Kaare Berntsen AS corrected PDMR filing. Preserve source-local timestamps and UTC conversions. Assertions: corrected filing links to prior filing; AT1 and Tier 2 remain distinct instruments; placement price is not exchange close; PDMR-associated purchase remains a separate transaction with unknown counterparty/allocation; reported formal mandate timing is attributed to secondary reporting and exact time remains unknown. Include negative tests preventing unsupported causal or misconduct conclusions.

### E. My Companies (upgrade existing watchlist; do not replace)

Existing `overview-watchlist-v99.js` reads browser-local keys `stockwatch-terminal-v31` and `stockwatch-v4-favorites`, max 100, and explicitly stores selections in this browser. Preserve backward-compatible local fallback. Target authenticated account-backed selections using the existing Nordl One account/dashboard persistence contract after inspecting its actual schema and APIs; do not invent a new account database or disturb saved layouts.

Selections use canonical issuer IDs, not ticker strings alone. Support individual companies and sector/category collections; avoid duplicate issuers across multiple listings while allowing explicit listing/share-class selection when needed. Newly admitted canonical companies become selectable automatically. Users can choose widgets and layout per dashboard; saved selections and layouts survive sign-out/sign-in and browser/device changes once account sync is implemented and accepted.

Initial widget catalogue: price/history with source and as-of time; financial performance; ownership/concentration; insider/PDMR activity; analyst revisions; news/filings; material events; market-impact studies; intelligence maps; coverage/freshness. Each widget must show unavailable/stale/rights-restricted states honestly.

### F. Menu and category integration

Current `sw2/menu-v2.js` has six groups: Overview, Markets, Companies, News & filings, Real economy, Data. Existing Real economy already contains Materials, Housing, Shipping, Aviation, Road & Railroads and Medicine. Audit all current routes before adding destinations. Banking and Insurance should use existing sector/category taxonomy and avoid duplicate pages. Infrastructure should reuse existing Road & Railroads, Grid & energy, Materials and relevant telecom/network equipment coverage; create a dedicated page only if inventory confirms a distinct useful workflow. Do not add duplicate menu entries.

### G. Acceptance gates

1. Unit tests for deterministic event types, multilingual aliases, confidence, deduplication, correction linking and source-issuer matching.
2. Historical replay of Instabank fixtures plus positive and negative controls across unrelated issuers.
3. Timestamp/session tests across UTC/CET/CEST, auctions, after-hours, weekends and corrections.
4. Ownership tests for nominee vs beneficial, partial data, nulls, share-class mismatches and incompatible ADV windows.
5. Existing watchlist localStorage migration/backward-compatibility tests.
6. Account sync tests against the actual Nordl One contract; verify existing saved dashboards remain intact.
7. 555-company canonical-directory reconciliation and duplicate issuer/listing tests; newly admitted company availability.
8. Browser acceptance desktop/mobile, light/dark, empty/error/stale/rights states, navigation and console.

No new schedules, increased polling, new paid sources, credentials, production writes, D1/Worker mutations, deployment, publication, company admission or restricted Sentinel data access are included in this plan. Any such action requires its existing separate approval.


### H. Collection, background processing and durable persistence (required architecture)

The Market Event Engine is not complete when a headline is classified in a GitHub Actions workspace. It must have a traceable, idempotent path into durable storage and a read API. Reuse the existing NewsWeb/MFN/SEC collectors, existing scheduled Stockwatch scan, existing authenticated `/api/news/ingest` Worker, existing D1 `news_items` archive and existing private R2 archive/receipt infrastructure. Do not create a parallel collector or duplicate Worker/database.

**Collector layer**
- Existing source adapters remain responsible for retrieval and source-specific rate/rights limits. Preserve raw source identifiers, original URLs, publication timestamps, source issuer codes and original headline; do not scrape/store publisher article bodies where prohibited.
- Existing scheduled scan remains the orchestrator for current sources. No new schedule or increased polling is part of this task. A separate Cloudflare Worker consumer/queue is only a future option if measured throughput/latency requires it and owner approval is recorded.
- Each collector emits a normalized source observation envelope: `observation_id`, `source_id`, `source_record_id`, `canonical_issuer_id` (nullable until matched), `instrument_id` (nullable), `source_published_at_raw`, `source_timezone`, `published_at_utc`, `observed_at_utc`, `retrieved_at_utc`, `source_url`, `raw_headline`, `content_hash`, `rights_policy_id`, `collector_version`, and validation status. Missing identities remain null, never guessed.

**Processing layer**
- Deterministic normalization and identity matching precede event classification. Event candidates retain classifier version, matched phrase/basis, language, identity tier and confidence category. A headline label is not verification.
- Corrections create a new immutable version linked to the prior source record/event. Replays are idempotent by stable source + record ID; a better identity match may enrich a record without overwriting original source evidence.
- Enrichment that requires additional data (ownership percentages, market ADV, exchange calendar) is a separate bounded join to already-authorized datasets. Missing, stale or incompatible denominators remain null with explicit status.

**Storage responsibilities**
- Git-backed monthly archives remain the durable public-source metadata fallback and reproducible build input; never rely on ephemeral runner files.
- Existing Stockwatch D1 Worker is the query/index layer for public-eligible news metadata. Its current `/api/news/ingest` contract accepts headline metadata (`news`/`disclosure`), is authenticated with the existing Worker secret, and writes to existing `news_items`; current schema does not yet store structured event fields. Extend the existing table/API through an additive, versioned migration after schema/readback review; preserve existing first-insert payload and idempotent upsert semantics. Do not silently alter the current ingestion contract.
- Proposed additive D1 entities: `source_observations` (stable source IDs and provenance), `classified_events` (event ID, canonical issuer ID, event type, classifier version, evidence basis, lifecycle and correction links), `event_observation_links` (many-to-many evidence), `ownership_observations` (dated holder/issuer/share-class facts), and bounded indexes by issuer/time/type. Prefer normalized tables and explicit foreign keys; avoid one giant JSON blob and avoid duplicating full headline data already in `news_items`.
- Existing private R2 remains for rights-cleared immutable source snapshots and large historical evidence where permitted, addressed by content hash and accompanied by manifests/checksums/retention policy. D1 stores searchable metadata, current projections, relationships and pointers, not bulk raw article bodies or an unrestricted market-data warehouse. Existing private archive index infrastructure is separate from the public news D1; do not mix databases or bindings.
- Public display, private retention, derived analytics and commercial/API redistribution are distinct rights flags. A technically accessible record is not automatically storable or publishable. Restricted Sentinel case material never enters Stockwatch public D1/R2 projections or Nordl One user widgets.

**Background Worker / queue responsibilities**
- Current scheduled GitHub Actions scan is the collector/orchestrator; current Cloudflare Worker provides authenticated ingestion and read endpoints. Keep those roles distinct: do not move collection into a new Worker merely for architectural fashion.
- If future measured need justifies asynchronous processing, use one bounded queue consumer to validate envelope, deduplicate, persist immutable observation, classify, write event links and update a rebuildable current projection. Require retry limits, dead-letter/quarantine, replay cursor, backpressure, idempotency keys, per-source budgets and observable freshness. No automatic retries for authorization/rate-limit failures.
- Worker handlers must enforce authentication on writes, least privilege, payload and batch bounds, schema validation, request timeouts, no secret logging, no public access to private evidence, and explicit 4xx/5xx behavior. Read endpoints expose only public-eligible projections and carry source/observed timestamps plus stale/unavailable status.

**Read path and dashboard**
- Stockwatch pages and Nordl One widgets consume the same versioned read contract keyed by canonical issuer ID. Public static snapshots remain a last-known-good fallback; account-specific company selections and widget layout are stored separately in the existing Nordl One account/dashboard service, not in Stockwatch public D1.
- My Companies stores canonical issuer IDs and optional explicit listing/share-class IDs, user sector selections, widget configuration and layout version. It does not copy market/event data into user records. Dashboard reads join user selection to shared public intelligence. New companies become selectable through the canonical directory without rewriting existing dashboards.

**Database and collector acceptance**
1. Inspect actual Worker bindings, D1 database identity, schema, migrations, existing writer concurrency and current archive receipts before any schema change.
2. Offline fixtures test schema migration, foreign keys, uniqueness, correction links, null handling, exact source timestamps, rights gating, and replay idempotency.
3. Test authenticated ingest against a local/isolated D1 fixture; unauthorized, malformed, oversize, duplicate and rate-limited cases must not mutate storage.
4. Test one approved bounded canary only after separate owner approval: immutable R2 object/manifest first where applicable, D1 write, exact readback, replay with no duplicate rows, health/freshness check and restore/rebuild path. No production write is authorized by this plan.
5. Verify the existing Git monthly archive still works if D1 is unavailable; the dashboard must show last-known-good with its real observation time, not pretend the latest scan is a fresh source observation.
6. Measure Worker CPU, D1 rows read/written, storage, egress, query latency, retry volume and archive growth before considering additional queues, schedules or services.

**Current verified baseline versus planned work**
- Existing: NewsWeb/MFN/SEC collectors; scheduled GitHub Actions orchestration; Git monthly news archives; authenticated Cloudflare Worker `/api/news/ingest`; D1 `news_items` schema and read endpoint; existing private R2 archive/receipt infrastructure.
- Not yet implemented in this workstream: structured event persistence in D1, normalized source-observation tables, ownership-observation tables, event correction/link tables, event query endpoints, async queue consumer, and account-backed My Companies persistence integration.
- This distinction is mandatory in status reporting. Do not claim that adding `eventTypes` to a generated news record means those fields have been stored in D1 or exposed through the API.


### I. Mandatory onboarding integration — apply intelligence to every new company

The existing onboarding path is already designed to propagate enabled companies into Stockwatch's canonical lists before the normal scan runs. Preserve and extend that path; do not create a second onboarding collector.

Verified current sequence in `.github/workflows/scan.yml`:
1. `scripts/sync_onboarding_registry.py --commit` runs first and syncs enabled signed-registry entries into the tracked universe.
2. `scripts/scan.py` collects existing listing prices/news/disclosures for the now-current watchlist.
3. `scripts/build_research_data.py` merges the scan output with retained records and runs `news_quality.annotate()`, which is where the new event taxonomy attaches to records.
4. Existing archive ingestion pushes headline metadata to D1 through `scripts/push_archive.py`; this PR extends it to submit structured event rows after news rows are acknowledged.

Therefore every newly enabled company that successfully enters the canonical watchlist is eligible for the same event classification and archive pipeline on the next scan, without a per-company event-engine configuration. This does NOT mean every possible source or dataset is automatically collected: onboarding's 13 research tasks, listed/unlisted distinction, source approvals, rights and capability-specific collector wiring remain controlling. Unlisted companies do not receive market-data tasks. No capability is collected until its source is approved and rights to collect/retain are confirmed.

Acceptance requirements:
- Add a synthetic offline listed company to a signed-registry fixture, run registry sync, and prove it appears in the watchlist before scan processing.
- Feed a source-linked disclosure for that new issuer through existing identity matching and annotation; assert event types are attached.
- Prove the archive uploader emits the event row with canonical source-news ID and ticker; verify news-first then event-second order.
- Repeat the scan/upload and assert no duplicate news or event rows.
- Repeat for an unlisted company and assert only its approved unlisted/news capabilities run; no price or market-data assumptions.
- Verify a paused company is removed only from onboarding-created rows and does not erase unrelated tracked data or historical evidence.
- Reconcile total enabled registry entries, canonical directory membership, watchlist/unlisted representation and source-capability approvals; preserve nulls and explicit gaps.

The event engine must be a default shared enrichment step for every eligible company, not an optional feature manually switched on one issuer at a time. New event types and future ownership observations should be added to the common schema/processing contract, while source-specific collectors are activated only through existing onboarding approvals.


### J. Ownership observations — schema candidate and onboarding boundary

A first additive schema candidate is provided in `database/0008_ownership_observations.sql`, following the repository's existing migration sequence: `0005_company_onboarding.sql` and `0006_onboarding_baseline.sql` already exist on main; event storage is therefore numbered `0007`. Never reuse migration numbers or assume filename order proves production application.

The ownership observation model stores dated source facts rather than a mutable current-owner field. It separates issuer, listing and share-class identity; holder legal-entity identifiers; direct registered, indirect, nominee/custodian, beneficial-owner, associated-entity and unknown roles; shares and/or percentage with optional denominator; as-of date versus publication/retrieval dates; source record and URL; confidence; rights-policy identifier; and supersession links. Nominee positions are never promoted to beneficial ownership without evidence. Unknown values remain null. New snapshots supersede by link and do not overwrite old observations.

Onboarding currently defines 13 capabilities in `worker/onboarding/identity.js`; none is explicitly named ownership. Do not silently add a fourteenth capability or pretend ownership collection is already wired. A future owner-approved change should decide whether ownership belongs under the existing `issuer_identity` capability or warrants a dedicated capability with an approved source/adapter, entitlement, cadence, backfill scope and collector. Until that decision and source rights approval, the schema is offline-only and no ownership collection runs.

Required ownership collector contract once approved: consume only due onboarding tasks with a valid entitlement; retrieve public source records within per-source rate/rights limits; emit one observation per dated holder/security fact; retain source-native holder classification; do not resolve nominees to beneficial owners by name similarity; validate share denominator and share class; store source timestamps separately; submit through the existing authenticated ingestion pattern; produce task receipt and exact count/digest; preserve last-known-good on source outage. Do not introduce a new recurring schedule or source activation in this PR.

Migration acceptance must run `0001_core.sql`, existing onboarding `0005_company_onboarding.sql` and `0006_onboarding_baseline.sql`, then `0007_classified_events.sql` and `0008_ownership_observations.sql` in an offline SQLite fixture. Verify all original tables remain, migration replay is safe, foreign keys and constraints work, nominee/beneficial distinctions survive, null values remain null, and multiple dated snapshots are append-only. Production migrations remain separately approval-gated.


### K. CI correction — migration test setup

The first CI run after adding ownership/event schema tests failed because `test_classified_event_schema.py` asserted that onboarding tables and the 521-row baseline existed but its setup initially applied only `0001_core.sql` and the event migration. This was a test-fixture omission, not a production schema failure. Corrected setup now applies, in order: `0001_core.sql`, existing `0005_company_onboarding.sql`, existing `0006_onboarding_baseline.sql`, then `0007_classified_events.sql`; ownership tests additionally apply `0008_ownership_observations.sql`. A follow-up cleanup removed duplicate onboarding migration application from the ownership test setup. The corrected exact head requires a fresh CI run; do not report green until its result is returned.


### L. Multilingual classifier and ownership adapter preparation

The event taxonomy remains deterministic and headline-only. Current version 1 is being expanded with Nordic-language aliases (Norwegian, Swedish, Danish and Finnish) and transliterations where source feeds omit diacritics. Keep language-specific phrase dictionaries explicit and versioned; do not translate full publisher text or classify based on inferred sentiment. Every emitted label retains its matched phrase as evidence basis. Unknown language/ambiguous wording should produce no event label rather than a guess. Regression fixtures include positive cases and unrelated/review-only negative controls.

Ownership collector adapter remains preparation-only until an owner-approved source and onboarding capability are selected. Adapter interface proposal:
- `capability_id`, `source_id`, `adapter_version`, `rights_policy_id`;
- `collect(task, cursor, issuer_identity)` -> source-native records + next cursor + source timestamps + coverage/status;
- `normalize(record)` -> one or more immutable `ownership_observations` with exact issuer/listing/share-class and holder role;
- `validate(observation)` -> schema, identifier, share-class, denominator, date, source-rights and duplicate checks;
- `receipt(run_id, task_id)` -> counts, as-of range, source digest, cursor and explicit no-data/partial/error reason.

Do not code a live adapter against a guessed source. Candidate sources must first be evaluated for public accessibility, legal entity and holder identifiers, nominee transparency, date semantics, historical coverage, rate limits, terms/retention, and whether the data can lawfully be displayed or redistributed. One source may support only one country or one ownership threshold; coverage gaps must remain explicit. Avoid deriving beneficial ownership from registered holder names alone.

Proposed collector quality gates: exact source fixture replay; identity matching confidence; same-holder alias collision tests; multiple share classes; nominee/custodian preservation; denominator changes; threshold-only filings; corrections and late filings; missing percentages; stale snapshots; pagination/cursor continuity; source outage; rights revocation; idempotent retry; and per-task receipts. Only after these pass should an owner-approved capability entitlement and bounded collection run be considered.


### M. Ownership API contract (private candidate, subject to the access controls in section P)

The existing Stockwatch Worker now has code-candidate routes for the ownership schema:
- `POST /api/ownership/ingest`: requires the existing `NEWS_INGEST_TOKEN`; validates holder role, issuer ID, shares/percentage, denominator, ISO as-of date, source ID/HTTPS URL, rights-policy ID, confidence and timestamps; caps payload size and batch count; deduplicates by immutable observation ID; writes bounded batches to `ownership_observations`.
- `GET /api/ownership?issuer=<canonical-id>` or `?holder=<entity-id|LEI|exact-name>`: bounded query returning dated observations with source and rights provenance. At least one filter is required.

The API does not resolve nominees to beneficial owners, infer missing percentages, or expose Sentinel/private case records. A source adapter must only submit observations after the relevant onboarding entitlement is active and source rights permit collection and retention. The current generic ingestion token is reused; no new credential or secret is created. Routes are not deployed, and schema is not applied to production.

Worker acceptance now includes auth denial, invalid percentage rejection before DB access, nominee-role/null-preservation, duplicate idempotency and bounded read tests. Exact-head CI is required before any further acceptance claim.


### N. Ownership source research — Nordic rights-aware source matrix (18 Dec 2026)

Initial public-source review identifies different legal and access models by country. A source being viewable in a browser is not permission for automated extraction, retention, derived analytics or redistribution.

| Market | Candidate source | Useful coverage | Rights / access gate | Initial engineering decision |
|---|---|---|---|---|
| Norway | Oslo Børs/Euronext issuer major-holding announcements; Finanstilsynet guidance | Threshold-crossing changes for regulated-market issuers with Norway as home state | Public issuer disclosures; threshold events, not a complete daily register. Preserve reporting entity, direct/indirect positions, voting rights/instruments and threshold date | First low-risk collector candidate using existing NewsWeb/MFN disclosure feeds; no new endpoint needed |
| Norway | Euronext Securities Oslo Public Shareholder Portal (aksjeeierregisteret.no) | Daily shareholder snapshots for most covered issuers; BankID and user profile required | Terms say use is for viewing/searching latest register; copying, downloading, transmitting, distribution, derivative works/analyses require prior written consent. Coverage is not universal | DO NOT scrape, automate, backfill, store or derive analytics from portal without written Euronext permission |
| Norway | Euronext Securities Oslo Top Shareholder Information / Organisational Shareholders | Official daily top-20 (extendable to 200) or all organisational holders | Commercial data products; contact Euronext for contract/licence and redistribution rights | Evaluate as licensed future feed; do not assume existing portal access grants API or storage rights |
| Sweden | Finansinspektionen Stock Exchange Information / major-holding notices; PDMR register | Publicly disclosed major holdings and manager/related-party trades | Public regulator registers; confirm terms, bulk/API conditions, permitted retention and redistribution before automated collection | Candidate for public-notice collector after rights/endpoint review |
| Denmark | Issuer announcements distributed through Nasdaq Nordic | Public issuer notices describing received major-holder notifications, e.g. NKT examples | Danish FSA OAM states major-shareholder and manager/related-party filings are not publicly accessible in OAM; public issuer announcement is the usable channel | Collect issuer-published announcement only; never attempt access to non-public OAM submissions |
| Finland | Issuer announcements / Nasdaq Nordic disclosures under Securities Markets Act Ch. 9 §10 | Public threshold notifications, including direct/indirect holdings and financial instruments | Issuer publishes; publication timing and corrected/supplementary information can vary. Euroclear Finland public shareholder register is office/phone access, previous-day only; no historical information by telephone | Use public issuer notices first; do not automate Euroclear office/phone service or imply historical bulk feed |
| Nordic cross-border | Licensed company/ownership data vendors (e.g. UC/Enento Business Insight Nordic) | Cross-Nordic ownership trees and direct/indirect relationships | Commercial API; obtain written scope, source provenance, historical depth, beneficial-owner semantics, redistribution and derived-data rights | Evaluate only under existing subscription/approval; no new paid activation in this workstream |

Primary public references reviewed:
- Finanstilsynet Norway major shareholding rules: https://www.finanstilsynet.no/en/supervision/market-conduct/disclosure-of-major-shareholdings/ (thresholds 5, 10, 15, 20, 25, 1/3, 50, 2/3, 90 for relevant regulated-market issuers; not a complete holder register).
- Euronext Public Shareholder Portal terms: https://www.aksjeeierregisteret.no/tos/?lang=en (BankID/profile; latest available register; copying, downloading, distributing, publishing or creating derivative analyses prohibited without prior written consent).
- Euronext Top Shareholder Information: https://www.euronext.com/en/products-services/top-shareholder-information and Organisational Shareholders: https://www.euronext.com/en/products-services/organisational-shareholders (commercial daily structured feeds).
- Sweden FI Stock Exchange Information: https://www.fi.se/en/our-registers/fis-marknadsregister/stock-exchange-information/; PDMR register: https://www.fi.se/en/our-registers/fis-marknadsregister/pdmr-transactions-register/.
- Denmark FSA OAM public-access distinction: https://www.finanstilsynet.dk/finansielle-temaer/kapitalmarked/selskabsmeddelelser and https://www.finanstilsynet.dk/finansielle-temaer/kapitalmarked/indberetninger-til-finanstilsynet-via-oam-systemet (major-holder/manager submissions are not public in OAM; issuer announcements and certain short disclosures are public).
- Finland Euroclear public register: https://www.euroclear.com/finland/en/services/Public_register.html (office/phone query, previous-day only, no historical information via phone); issuer notice example: https://view.news.eu.nasdaq.com/view?id=b6b6d127a00a7d2a9cadbadc20c2d6a12&lang=en.
- ESMA practical guide to national major-holdings notification publication: https://www.esma.europa.eu/sites/default/files/library/practical_guide_major_holdings_notifications_under_transparency_directive.pdf.
- UC/Enento Nordic ownership API product: https://developerportal.uc.se/api-products/business-insight-nordic-50/181 (commercial service; requires contract and rights review).

**Recommended staged coverage:** Stage 1: use existing public issuer announcements and existing NewsWeb/MFN feeds for major-holding threshold events and PDMR notifications in supported markets. Stage 2: add public regulator registers where documented machine access and rights are confirmed. Stage 3: consider Euronext/UC licensed daily snapshots if commercial terms and budget are separately approved. Do not promise complete shareholder coverage from public threshold notices; show snapshot dates, thresholds, nominee limitations and coverage gaps.

The ownership observation schema is a storage contract, not an entitlement. Every adapter must be blocked unless source rights permit automated collection, retention, derived analysis and intended user display. A rights-denied source returns an explicit unsupported/permission-required status, never a browser-scraping fallback.


### O. Critical collector gap found — ownership notices were filtered as routine

During review of `scripts/scan.py`, found that the existing `ROUTINE` suppression tuple included generic markers `flagging` and `mandatory notification`. The regulated NewsWeb/MFN disclosure loop discarded any matching title before it could enter the company news/filing archive. This risked suppressing precisely the major-holding threshold notices and PDMR transaction notices needed by the ownership intelligence pipeline.

Corrective change in this branch: `is_routine()` now exempts recognized major-holding and PDMR notice phrases (English and Nordic variants) before applying generic routine suppression. Genuine routine buyback tallies, financial calendars and interest-rate fixings remain suppressed. The event taxonomy adds `major_holding_notification`; it is included in the D1 allowlist, Worker validator and archive uploader. It records the disclosure as an event only; it does not fabricate holder quantities/percentages or create an ownership observation from a headline.

Regression coverage: positive cases for English major-holdings, Norwegian flagging, Swedish flaggningsmeddelande, Finnish liputusilmoitus and PDMR notifications; negative controls preserve suppression of actual routine reports. This is a high-priority completeness fix for the ownership collector plan. Exact-head CI is required before acceptance.

### P. SW593 private integration review, 21 December 2026

**Release boundary.** The event and ownership routes remain off unless `MARKET_INTELLIGENCE_ENABLED=1`. No setting or production migration was applied. A separate Owner decision is required for activation, schema changes and any new credential. After activation, ingestion still requires the existing archive credential. GET requests require a separate server-side `MARKET_REVIEW_TOKEN`. An absent or reused credential denies reads. Keep both out of browsers and public dashboards. A source URL or rights label on a row does not grant publication rights.

**Data checks.** Keep the news upload independent of optional event classification. In review, check invalid dates, multilingual batch sizes, conflicting IDs in one submission and replay against the actual SQLite schema. Acknowledgements count accepted input rows. Replaying a previously stored ID keeps its original record. Corrections need a new ID and a reference to the original. Nominee positions do not establish beneficial ownership.

**Integration.** The failed directory proof predates the rebuild in #607. Verify the combined tree against current main, including #591 profiles and the issuer directory test. Do not copy stale directory snapshots from the feature branch. The existing watchlist and My Companies proposal remain separate from this private API. No new issuer is admitted by this change.

**Rollback.** Keep the feature off and continue ordinary news uploads without the event flag. If a later release fails, restore the prior Worker and retain data for review. Do not reverse migrations automatically.
