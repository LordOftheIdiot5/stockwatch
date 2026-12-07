# Stockwatch new-design rebuild — handoff plan

Revision 3 · 2026-12-07 · Owner-approved (option 2: real rebuilds, page by page). Part of **M08 — specialist product completion** in the [consolidated delivery plan](NORDL-CONSOLIDATED-DELIVERY-PLAN.md).

This file is self-contained: a new session or tool can pick up the next batch from here without the original conversation.

## Goal

Every page in the Stockwatch menu uses the new design (the one on the front page, `index.html`). The owner chose **real rebuilds**, not a reskin of the classic pages: each classic page gets a new page with the new layout, and the menu points to it.

## Owner rules for this work

- Build each new page **next to** the classic one (`name-v2.html`, or fold it into an existing new page). Never delete or rewrite the classic page: it is the rollback. Every new page links to its classic version (top bar and sidebar-foot button).
- Keep everything the classic page shows that is real data. Leave out duplicated controls and dense side panels. If the data has no dates, say so on the page; never present undated values as a history.
- Merges happen **only on the owner's explicit OK**, and only **after CI has finished**. Report CI honestly.
- Never print or log secret values; the owner enters tokens and pays for services.
- Use registered or free APIs unless there is a clear terms restriction, and stay inside free limits.
- One batch = one PR. Test at 1440 px and 375 px, with no sideways overflow and no console errors from the new files.

## Status (2026-12-07)

Verified current main menu: **29 entries, 11 new-design destinations sharing 6 rebuilt HTML files, 18 classic destinations sharing 17 files.** Owner screenshots show 30 entries because Price History was present in the previous menu. Its removed dedicated functionality must be compared before retirement. PR #471 merged; Batch 2 is next.

| Page | New file | State |
|---|---|---|
| Today (map, heatmap, headline) | `index.html` + `sw2/stockwatch-v2.js` | Live. Map replay "Last 30 sessions" #468 |
| All companies + company pages | `company-preview.html` + `sw2/company-v2.js` | Live |
| All news | `news-preview.html` + `sw2/news-v2.js` | Live |
| Market workspace | `workspace-v2.html` + `sw2/workspace-v2.js` | Live, #470 |
| Stocks & sectors | `stocks-v2.html` + `sw2/stocks-v2.js` | Live, #470 |
| Research terminal + Compare | `terminal-v2.html` + `sw2/terminal-v2.js` | Merged #471; live route requires browser recheck. |
| Price history | folded into company pages (they show the last 30 closes) | Removed from current menu in #471; audit licensed historical functionality before treating as complete. |
| Classic pages (all) | `sw2/classic-theme-v2.css` | New colours only (#469). Fonts are NOT changed: the bigger font broke the first-fold heatmap check |

## Navigation defect audit and exact inventory
Main ca332e65e96c8be4ef6115fc5f7dfd8ccb87dd83: six new HTML files (index, workspace-v2, terminal-v2, stocks-v2, company-preview, news-preview) use the new sidebar. Menu counts by group (new/classic): Overview 3/0; Markets 2/3; Companies 2/4; News & filings 2/2; Real economy 1/4; Data 1/5. Six classic routes lack the desktop sidebar markup: unlisted.html, directory.html, search.html, data-products.html, research.html, welcome.html. A shared menu script alone cannot create a missing classic sidebar. Prioritize Unlisted and the other sidebar gaps after Batch 2, using real rebuilds and retaining classics. Do not silently drop Price History, company comparisons, source flags, calculators, charts or data; compare feature parity explicitly.

Acceptance: enumerate every menu destination from the shared menu, navigate directly and through links at 1440 and 375 px, check active item, persistent desktop sidebar/mobile drawer, source rendering, meaningful interaction, no horizontal document overflow, no console errors from new code. Keep legacy-link rollback. No merge without owner approval and completed CI. Batch 2 draft: four new preview routes under development; keep production menu on classic destinations until full parity, all-HTML cache version bump, manifest and browser acceptance are ready.

## Remaining batches (do in this order)

The "data" column lists what the classic page's scripts load. Pages marked *v4* get their data through `v4.js`; read `v4.js` for the paths.

### Batch 2 — real economy
| Classic page | What it shows today | Data | Plan |
|---|---|---|---|
| `shipping.html` (Maritime atlas) | Port map, connectivity, RoRo traffic, offshore rates, USDA ocean rates, freight routes | `shipping-world-atlas-v118.json`, `shipping-world-borders-v119.json`, `shipping-ports.json`, `shipping-connectivity.json`, `shipping-roro-traffic.json`, `offshore-rate-evidence-v117s.json`, `shipping-usda-ocean-rates-s1.json`, `freight-routes.json` | `shipping-v2.html`: map first (reuse the Equal Earth approach from `stockwatch-v2.js`), rate charts with `multiChart`, listed shipping companies from `universe()` |
| `commodities.html` | Commodity prices and related listed companies | *v4*, plus `economic-feeds.json`, `open-data.json` | `commodities-v2.html`: price tiles, `multiChart` comparisons, companies per commodity |
| `materials.html` | Mineral facilities atlas, global facilities | `mineral-facility-summary-n78.json`, `mineral-geography-n82.json`, `global-facilities-h95-pilot.json` | `materials-v2.html`: facility map + list, link companies |
| `real-estate.html` (Housing) | Prices, mortgage, supply, affordability, completions for NO/SE/DK/FI/NL/UK | `housing-*.json` (many) | `housing-v2.html`: country chooser, indexed comparisons, latest-value tiles |

Menu rule: Commodities, Materials and Housing must stay in **one menu group** (classic scripts expect it).

### Batch 3 — companies and markets extras
| Classic page | Data | Plan |
|---|---|---|
| `directory.html` (Instrument directory) | `instrument-directory.json` | Fold into All companies (`company-preview.html`): add the identifier fields (ISIN, MIC, FIGI) to the list and search |
| `search.html` (Global search) | `instrument-directory.json`, `issuer-identities.json`, `research-index.json`, `news-archive.json`, `free-research.json`, `freight-routes.json` … | Fold into a site-wide search box in the new top bar, plus a results page `search-v2.html` |
| `unlisted.html` (Unlisted & IPO watch) | `unlisted-news-latest-n41.json`, `unlisted-news-reviewed-n41.json`, `instrument-directory.json` | `unlisted-v2.html` |
| `intelligence.html` (Intelligence graph) | `company-relationships.json`, `free-research.json`, `hydro-plants-v1.json`, `shared-energy-context.json` | `intelligence-v2.html`: relationship graph + company links |
| `investment-themes.html` (+ Opportunity radar) | `grid-evidence-registry-v1.json`, `grid-financial-evidence-n55c.json`, `opportunity-radar-n86.json`, `sec-companyfacts/index.json` | `themes-v2.html` with the radar as its first tab |
| `spreads.html` (A/B share spreads) | *v4* (daily A/B indicators) | `spreads-v2.html`: the ratio series with `multiChart` |
| `shorts.html` (Short positions) | *v4* | `shorts-v2.html` |

Menu rules: Intelligence graph, Investment themes and the radar link stay in one group; Stocks and Unlisted stay in one group; **Search and Data products stay in the last group and in the last drawer section**. `v4.js` used to re-add About, Directory, Methodology and Intelligence links when they were missing. Since #471 it skips this when the shared menu is present, but `browser_check_shell_v47.py` still asserts some of these links, so update the test when a link changes.

### Batch 4 — news, calendar and data pages
| Classic page | Plan |
|---|---|
| `news.html` (classic news) | Fold into All news (`news-preview.html`); add anything missing (Nasdaq notices, catalyst evidence) first |
| `calendar.html` (Earnings calendar, `events.json`) | `calendar-v2.html`: month and list views |
| `data-products.html` | `data-products-v2.html` |
| `research.html` (Methodology) | `methodology-v2.html` |
| `health.html` (Data health) | `health-v2.html`: source freshness, price coverage (`daily-price-coverage-v105.json`), collectors |
| `welcome.html` (About) | `about-v2.html` |

## How to build a page

1. **Shell.** Copy `terminal-v2.html`. Change `<title>`, the meta description, the `sw2-preview` line and the classic-page button, the page stylesheet (`sw2/<page>-v2.css?v=x01`) and the module script (`sw2/<page>-v2.js?v=x01`), and replace everything between the header and `<footer class="sw2-foot">` with the page's own sections.
2. **Shared code.** Import from `sw2/common-v2.js`:
   - **Formatting:** `$`, `esc`, `safeUrl`, `num`, `nf`, `pct`, `day`, `longDay`, `median`, `norm`
   - **Data:** `loadAll({key: path})`, `sessionDate(signals)` (use this, never `marketComparisonDate`), `universe(d)`. `universe` returns every listing with `c` (scan price), `ms` (Marketstack close) and `fund` (ESEF or SEC figures).
   - **Watchlist:** `favorites` (shared with the classic pages: `localStorage['stockwatch-v4-favorites']`)
   - **Charts and UI:** `spark`, `lineChart`, `multiChart(host, labels, series, {unit, base})`, `SERIES_COLORS`, `tooltip`, `drawer`, `fresh`
3. **Style.** Start the page CSS with `@import url("workspace-v2.css");` (cards, lists, tables, chips, stars). Use the kit tokens (`--nk-*`). Colours:
   - Up/down: `--nk-up` / `--nk-down` (colour-blind-safe blue/orange).
   - Compared series: `SERIES_COLORS`, in that fixed order.
   - Any new categorical palette must pass the dataviz validator on surface `#101a2a`.
4. **Escape everything** that comes from data (`esc`, `safeUrl`). Links to sources open with `rel="noopener noreferrer"`.
5. **Menu.** In `sw2/menu-v2.js`:
   - Point the menu item at the new page and add a hover description in `DESC`.
   - Add a `current` mapping so the classic page still highlights the right item.
   - Bump the version in **every** HTML file: `menu-v2.js?v=mNN`. Today it is `m07` on main and `m08` in #471.
6. **Publishing.** Add each new file to `scripts/public-pages-manifest-v122.json` **and** to `PATHS` in `scripts/verify_pages_release.py`. The build publishes only listed files.

## Checks

- Run tests as `python tests/<name>.py`; local `pytest` is broken by an unrelated package.
- **Menu and shell:** `browser_check_shell_v47`, `browser_check_mobile_v48`, `browser_check_sitewide_v111`, `browser_check_brand_navigation_v112`.
- **Unit tests:** `test_shell_v47`, `test_v4_structure`, `test_asset_cache_v96b`. The `v4.js` query must keep `release=v96b-20261121`.
- Also run the page's own classic checks if the page's script is touched.
- **Tests that hard-code menu links** (`browser_check_shell_v47.py`): update them to the new hrefs. That is expected; do not weaken other assertions.
- **Known flake:** `browser_check_sitewide_v111` can miss the terminal `h1` (drawn by `terminal.js` after load). Re-run before treating it as real.
- **Known failures on main, not caused by this work:**
  - "Shipping Nordic EU and NavProfit integration" (expects 2026-Q2, data is Q3)
  - `browser_check_v21` / `v28` / `v29` / `v60`, `source_integrity_v96`
  - 12 Windows-only unit tests

## Gotchas

- Classic pages load `sw2/menu-v2.js` **synchronously, just before `shell-v47.js`**, and the menu writes the classic markup. Hidden duplicate links broke the release checks once (#457 → #460).
- GitHub Pages lets browsers cache files for about 10 minutes. After a release, a visitor can see the old menu until they press Ctrl+F5. This is not a bug in the release.
- `coverage-summary-v2` (Worker) and the research API only allow `https://stocks.nordl.dev`. On localhost those cards show their "could not be reached" text.
- `data/marketstack-closes-v1.json` stays empty until the weekday job's first run on main (22:40 UTC). Pages must handle 0 rows.
- The 30-point `spark` in `signals.json` is the **last 30 trading-day closes** (no dates). Label it that way.
- Write project files without a UTF-8 BOM.

## After the last batch

- Every menu item opens a new-design page; classic pages are reachable only from the "classic" links.
- Then decide with the owner whether to retire classic pages (separate decision, never automatic).

## Batch 2 draft parity checkpoint
Four new preview files share sw2/real-economy-v2.js and .css. They read the existing published snapshots; no new collectors, rights or storage. Shipping: port point map/list, dated official costs/connectivity/throughput/Ro-Ro, USDA indications, offshore issuer dayrates, route definitions, operating history and investments. Commodities: saved market references with range and source type, dated official energy/industry series, sector research candidates (not verified commodity exposure). Materials: point map, facility detail and owner fields, US facility summaries, searchable mineral production/reserve records. Housing: source-specific country/property/metric/city selection, period charts and indexed comparison, mortgage/rent/permit/income/overburden/completion charts. **Not ready for menu cutover:** Shipping regional and voyage/scenario tools, route map layers and maritime pulse comparisons need parity; commodity-specific issuer evidence links need reconciliation; Materials polygon geometry and mineral historical trend comparison, exact issuer links need parity; Housing map/geography, dedicated mortgage calculator and company research need parity. Verify data availability, flags, chart ranges, navigation, full classic functionality and screenshots. Direct previews intentionally do not replace menu links yet. One draft PR for the entire batch; continue here, no new overlapping PR. All 17 legacy destinations remain unchanged except future required cache tags. No merge or deployment until explicit owner approval after complete CI and parity.

Batch 2 second implementation: reuses existing StockwatchVoyage model without altering its source; adds mortgage scenario with editable assumptions and dated source-rate transfer, USGS mineral history by exact measure/units and geography with missing-year gaps, and published European representative geography map. Added scenario and map interaction assertions. First candidate 7af9c1e34a4d540f4dc83ebace6dfba3940fbfef passed 8/8 focused browser checks (run 47840890219, artifact 16068258738) and seven of eight workflow gates at checkpoint; newer revision requires renewed acceptance. Remaining: full legacy parity, source-compatible calendar gaps/normalization, regional shipping layers and polygon features, exact issuer links, menu switch and full-site regression. No deployment.

Batch 2 third implementation: original maritime layer row validation ported from shipping-atlas-v118.js (six selectable layers, including an explicit empty AIS layer), country boundaries, schematic USDA routes, map zoom, and existing maritime pulse calculations reused. Materials now draws all four historical district polygons, preserves points separately and offers layer selection. Existing company driver profiles and exact issuer-disclosed graph relationships appear in separate evidence tables; links only where listing ID resolves in the existing universe. No inferred facility ownership or causal claim. Housing lists sector candidates and the existing documented property relationship. Expanded browser assertions cover country layers, route lines, empty AIS, polygons and evidence. Prior a95ad44 candidate focused calculator/map browser step passed; newer revision requires renewed tests. Remaining before cutover: date normalization and gap-safe calendar charts, missing classic feature checks (regional view/port grouping, source-level validation and linked housing map selection), all destination active states, complete CI and visual screenshot review. No production menu switch or merge.

Batch 2 fourth implementation: canonical calendar period parser, explicit missing periods, incompatible unit/cadence rejection, same-period comparison, non-indexed interest-rate comparisons, source snapshot precedence for overlapping housing history (longest usable series, never stitch revisions), source flags retained. Preview routes link to one another and highlight the correct menu entry; shared production menu remains unchanged. Seven deterministic calendar tests plus existing browser acceptance. Third revision focused browser step passed (47842509672); full workflow and new candidate remain pending. No merge or deployment. Remaining: linked housing map selection, region/port grouping parity, full navigation cutover plus all-HTML cache rollout, actual screenshot review and owner approval.

Batch 2 fifth implementation: port-only grouped map markers with region fit, individual port records always retained in searchable list, cluster zoom and keyboard controls; no grouping of country measurements or freight rates. European housing map uses exact published geography/country matches to select a real source series; retained measure/property selection when available, otherwise clearly labelled matching series. Map placed above housing explorer, selection links to the chart. Source notes/licence and unavailable snapshot paths are visible. Prior 98d0626 focused browser step and screenshot upload passed (47843179287); wider workflow still running at review. New tests assert cluster zoom, Nordic region fit and Helsinki map-to-chart link. Existing classic pages and shared production menu untouched. No merge or deployment. Still to finish: precise legacy feature inventory (including regional/operating economics, company and facility detail links and source validation), shared menu candidate cutover and screenshot review.

Batch 2 sixth implementation: previous focused gate 47844327230 failed after three desktop views on mixed-case Helsinki KPI assertion; design kit uppercases .nk-label. Strengthened test to inspect selected city option, exact raw label text, actual displayed nonempty value and chart; root cause remains to be confirmed by rerun. Restored regional shipping country comparison using original Eurostat/World Bank validation, same-quarter annual change and original SSB/Kystverket links. Offshore charter economics loads unchanged classic StockwatchOSVEconomics.compute (no classic auto-mount on new body), validates original dated issuer dayrates, keeps editable assumptions and excludes broker prices; deterministic contribution and invalid billable-days assertions added. New candidate requires CI. Production shared menu remains unchanged; no merge or deployment. Visual review and parity checks remain required.

## Batch 2 shared-menu candidate
Revision 3ce08cde7c5cfad6ed7cedc6447cb9c1fd294bb5 passed all eight focused desktop/mobile checks (47845586622, artifact 16072236177), including exact Helsinki selection and both shipping calculators. Seven of eight workflows completed successfully; visual audit still running at review. Candidate shared menu m09 switches the four Real economy links together and maps classic routes to their successor active item. All HTML references bumped uniformly; no classic content removed, old URLs remain direct rollback links. Removed temporary page-local menu override. Candidate browser checks navigate from homepage desktop/mobile, verify all 29 manifest destinations and check classic menus for duplicate/obsolete links. **Not production acceptance:** CI must pass on latest head, screenshot/manual review and any specialist parity gaps must be resolved, then obtain explicit owner approval. Candidate 15/29 new-design destinations (10 files), 14 classic destinations. Main remains 11/29 until merge/deployment. Next batch: Unlisted Companies first. Do not start overlapping PRs.

## Batch 2 menu-cutover regression checkpoint
Candidate a2e7fd69621707ec5578c9766ebb0a09c7e17e4a: 18/22 workflows passed, including final research release checks and 8 focused browser views (47846812216, artifact 16072640228). Four failures: N76 and visual audit both used the retired materials.html menu href; N77 used the retired real-estate.html href; regional shipping test assumed Denmark 2026-Q2 must remain latest even after published Q3 (5,680 thousand tonnes). Fix the two old navigation tests to navigate to successor routes and assert active links, then explicitly open the retained classic route and preserve every legacy assertion. Shipping regression retains exact earlier values, verifies distinct numeric quarterly observations and exact latest-history equality. Added explicit USGS source schema validation, facility totals, missing-sentinel display, disclosure links, and the historical Minera Exar record acceptance on the new page. CI required again; no merge. Still required: manual screenshot review, specialist parity gaps (ranked housing comparisons and material/commodity-specific links) and owner approval; do not mark as complete prematurely.

Manual visual review (artifact 16072640228, a2e7fd6): inspected the eight actual screenshots. Common branding and dark design are consistent; full-page captures after interactions displaced the sticky menu, and mobile document lengths (18,419 px Commodities, 15,192 Housing, 69,678 Materials, 40,417 Shipping) are excessive. Candidate refinement bounds data-table scrolling, uses 10 rows/mobile and 20/desktop per page without truncating records, compacts mobile KPI/control layouts, adds keyboard-operable section selection covering every section, and captures separate first-fold screenshots before interactions plus full-page screenshots at scroll top. Verify screenshot results and measured heights on latest CI; no new dataset/collector changes. Earlier failure-fix candidate tests were running at this refinement checkpoint. Still no merge.

## Batch 2 final specialist parity additions
Compact revision cec60a0 passed 8/8 focused browser checks and 21/22 workflows at review (visual audit pending). Mobile document heights before → after: Materials 69,678 → 8,776; Shipping 40,417 → 17,691; Commodities 18,419 → 4,722; Housing 15,192 → 11,289 px. Artifact 16074601217. Added same-source, same-geography-level, same-property-type, same-period housing comparison with reported flags and click-to-select historical series, UK source attribution. Added exact reviewed company-driver selectors for commodities/materials: Norsk Hydro aluminium/alumina context; Frontline Brent context only; explicit unknown state for other materials, no invented exposure. Added focused checks for Oslo Q3 2026 101,568 NOK/m² and reviewed/unknown material links. New revision requires renewed CI and screenshot review; no production merge. Continue to Unlisted only after acceptance/owner approval of Batch 2.

## Batch 2 owner approval and merge / Batch 3 start
Owner approved PR #473 after exact candidate 16b2a909e9aaa0778e2f7958d9aaf27be82448ef passed 22/22 workflows. Merged 978ddbad83a429e7805c5ab9fff9981f0e737ac0, retaining concurrent main data refresh. Production deployment run 47853577610 must pass exact published-file verification before claiming live acceptance. Batch 3 draft begins from this merge: Unlisted Companies uses new shell, 21 existing watchlist records, five listing milestones, Hasko handoff, separate grid operating businesses and Prolec acquisition evidence, reviewed and named-reference news filters with explicit source health. Preserve all original links and classic N41 test suite. New direct preview route only; shared production menu remains unchanged until Batch 3 parity, CI, screenshots and owner approval. One batch PR; next continue directory and search on same branch. No new collectors or resources.

## Batch 2 production acceptance and Batch 3 directory
PR #473 production deploy 47853577610 and Scan succeeded; 150 unique asset hashes matched, all four new direct routes served. Candidate 22/22 CI passed. Independent public fetch returned pre-JavaScript HTML only; interactive production browser verification still separate. Production coverage 15/29 destinations. Batch 3 PR #474 Unlisted first focused browser step passed at 1440/375, including source failure isolation (47854225794); wider CI pending at review. Directory v2 added: reference-only OpenFIGI 3,458 records in eight venues at baseline 2026-12-07 12:56:28 UTC, six completed traversals, partial XETR/XLON; search identifiers, MIC filtering, bounded paging, exact source counts and venue collection states. Ticker search opens monitored stock screener, not an asserted identity match. Original directory retained; preview pages link together, no shared production menu change. New browser checks for source count parity, filters, pagination, missing source and navigation. Continue Global Search next after focused checks. No new collectors or storage.

## Batch 3 Global Search preview
Directory candidate 56b85ac focused Batch 3 browser step passed (47855245399); at review five of eight wider workflows succeeded, three running. New search-v2.html uses the shared new shell and the existing StockwatchGlobalSearch build/ranking engine unchanged, with all nine existing public index paths, six categories, URL query/filter, bounded pagination, explicit index availability and category counts. Instrument results open Directory v2 by FIGI; company results open the company research search by listing ID (not an inferred identity); freight results open Shipping v2. Original news, official dataset and catalogue destinations retained. Three Batch 3 previews link together; shared production menu remains unchanged. Added focused browser checks and publication allowlist. Site-wide top-bar search box and full navigation cutover remain pending, as do latest-head CI and screenshots. 18/29 implemented, 15/29 previously deployed; next Intelligence graph. No new collectors or resources, no merge without explicit owner approval.

## Batch 3 Intelligence Graph preview
Global Search c1cd3ad passed 8/8 workflows, including final research release 47856087633 and visual audit 47856087807. Intelligence v2 added: existing issuer-disclosed validator and neighborhood engine; 40 entities, 34 disclosed relationships and 532 separately counted review leads at source baseline; type/depth filters, directional network, exact source and amount semantics, reviewed ownership records and accounting periods; classic curated listing universe and typed graph validators retained; sector peers with paging, context availability and original industry-driver component; original NVE zone component and US reference cohort. Preview links now connect four Batch 3 destinations, no shared production menu change. 19/29 implemented, 15/29 previously deployed. Latest CI and screenshots pending. Legacy ownership parity still needs related dated quote and investee freight observation comparison; industry source/chart style and links need manual review. Next themes/radar after acceptance. No new data, collectors or merge.

## Batch 3 Themes / Opportunity Radar preview
Intelligence candidate d74c704 at review 5/8 workflows successful, three still running; focused browser gate had not yet run. Restored related dated share-price display and original validated investee freight observation on Intelligence v2. Themes v2 retains all six classic research views, reviewed source content and existing N86, N99, N101 and N55b engines; preview-specific directory script preserves original N55 data logic but delegates navigation to new radar-first shared-shell controller. Existing legacy specialist anchors remain where replacement parity is not established. Source baseline 571 exact listing IDs (500 baseline, 21 grid expansion, 50 US reference), 12 business areas plus mixed, 28 grid references, eight specialist radar candidates. Neither unique issuers nor verified valuation counts. Both menu destinations connected within Batch 3 preview only; 21/29 implemented, 15/29 previously deployed. Added focused tests for filters, NVIDIA quarterly history, grid and financial records, all tabs, mobile/desktop navigation, source isolation. CI and screenshots pending; original classic route unchanged. Next spreads and short positions after acceptance. No new collectors, subscriptions or production changes.

## Batch 3 A/B spreads preview and Themes acceptance fix
Candidate d842cce had six successful workflows, final research failure (47859326545 job 146768828209), visual audit running at review. Exact failure: Themes tab test line 49 immediately checked #theme-sectors visibility after click; hashchange is asynchronous. All preceding focused checks, including Intelligence ownership and freight regression, completed. New Themes controller switches panels synchronously on tab click, preserves hash/back navigation and waits for visible target in browser acceptance (assertions retained). Spreads v2 implemented using original pure scanner comparison, switching, review and aligned-history logic plus Quant and NativeChart authorization. Baseline 12 tracked pairs, nine separate candidates, 21 feed diagnostics, 180 matched-session snapshots (15 per tracked pair), zero public licensed history entries. No backfill or fabricated history; dated calendar spacing, keyboard inspection, range controls, statistical reference band, rolling summaries, historical rights checks, local watch settings retained. Browser checks for counts, exact dates, zero-cost conversion, invalid inputs, watch persistence, missing context and mobile/desktop. New preview links only. 22/29 implemented, 15/29 previously deployed. Latest CI and screenshots pending; next Short Positions, then full menu cutover and parity/visual review. No new collectors or resources, no merge.

## Batch 3 Short Positions preview
A/B candidate 7af130b at initial review five workflows passed, three running. Short Positions v2 uses existing signals, watchlist and source-health snapshots. Baseline 14 monitored disclosure records (nine positive, five zero), highest Scatec 5.58% dated 2026-12-04; source diagnostics separate from holding observation date. Removes classic requirement for a share price before displaying an otherwise valid disclosure; current baseline counts unchanged. Actual last vs previous percentage-point differences, no implied daily change, no fabricated history, bar chart uses dated snapshots only; filters, sorting, direct exact listing links, explicit unavailable source status and zero versus missing distinction. Added desktop/mobile acceptance and failure isolation tests. All eight Batch 3 destinations implemented and connected within preview only; 23/29 implemented, 15/29 previously deployed. Next full Batch 3 parity review, shared menu cutover candidate, screenshots and completed CI, then explicit owner merge approval. No production change, new collector or storage.

## Batch 3 integrated menu cutover candidate
Shorts candidate 4e53351 focused all-eight-destination browser step and screenshot upload passed (47861354264, artifact 16078867499); six of eight overall workflows passed at first review, final release and visual audit running. Shared menu cutover maps all eight Batch 3 destinations, preserving classic pages and rollback links; Investment Themes explicitly opens sector hub while direct themes URL and Radar open opportunity view. New-shell global query form submits to search-v2 without extra index loading; classic quick-search global result points to successor. Existing classic initialization retained before navigation-only migration to avoid duplicate injected links. Legacy browser tests updated only for changed navigation destinations; N55 explicitly returns to classic route after verifying new radar link. Added 16 real menu navigation checks at 1440/375, active states, rollback links, global search submission, screenshots and classic availability. Cache tag rollout pending. Latest-head CI, manual screenshot review, additional legacy regression and specialist-link parity verification remain mandatory before requesting owner approval. No merge/deploy. No data or collection changes.

Cache rollout complete across the 41 published HTML documents: menu m10 and shared new-shell CSS p10 where applicable, Themes controller t02. Four consecutive cache-tag commits complete the candidate. Full integrated CI and manual screenshot review are still outstanding.

## Batch 3 manual visual review and mobile refinement
Previous fully accepted candidate 4e53351 passed 8/8; actual artifact 16078867499 downloaded, 28 PNGs reviewed by first-fold contact sheets and full-page dimensions. Seven physical workspaces, eight menu destinations. Mobile full-page heights: Unlisted 7281, Directory 3416, Search 2079, Intelligence 11249, Themes/Radar 9390, Spreads 7673, Shorts 2842 px. Common brand and dark shell consistent. Improve long mobile research pages with sticky horizontally scrollable section navigation, keyboard-focusable bounded evidence lists preserving all DOM records and existing paging, compact two-column numeric spread summaries, shorter UTC scanner timestamp (full source timestamp retained in title/status). Distinguish newer matched observations from strict last-closed-session threshold comparison; no change to threshold logic. Integrated candidate 7cb350b triggered 23 workflows, most queued at review. New mobile overflow/focus checks added; actual revised heights/screenshots require latest CI, not yet measured. No new data, infrastructure, collectors or merge. Manual review was of preceding candidate, not latest cutover.

## Batch 3 owner-approved merge and Batch 4 start
Owner approved PR #474 after 23/23 acceptance on c5af853; squash merged as 3a1a6b9 on main. Final visual evidence artifact 16077954274, acceptance comment 7488536195. Production deployment verification pending at branch creation (public endpoint probe unavailable and merge workflows not yet listed). Batch 4 branch feat/rebuild-news-data-batch4 starts with new news-desk-v2.html alongside unchanged classic news.html and all-company news-preview.html. Retains the classic latest 100, complete local archive, monthly archive and user-triggered exact-ticker D1 search; reuses original Grid Updates, Nasdaq Nordic notices and catalyst modules with existing anchors. Source baseline 100 recent, 4,336 archived records, 496 issuer-verified and 1,408 identity review candidates in dated quality snapshot. Counts separate from broader news coverage. Stricter issuer label requires original issuer code, source issuer, regulatory flag and strong relevance; unverified associations remain reviewable. Responsive paged results, keyboard regions, section navigation, existing source paths, no new collectors. 24/29 implemented; production status of Batch 3 pending verification. One draft PR for Batch 4; no shared menu change until integrated acceptance. Latest CI and screenshots pending; next calendar after parity.

## Batch 4 calendar and news regression correction
Batch 3 deployment verified 172/172 published assets, six excluded paths 404/410 (run 47865913537). News candidate c89f830 failed strict headline comparison: archive contains repeated whitespace; test now checks nonempty rendered exact record IDs, evidence flags, source URLs and whitespace-normalized headline, without weakening issuer guard. New calendar uses actual events.json (zero stored entries at baseline) and strict recent issuer disclosures from news-latest (two qualifying records at baseline). Full archive has 482 strict qualifying records, distinct from aggregate quality counter. Separate date/filing panels, filters, source availability, no invented dates, explicit coverage gap; test fixtures for future, provisional, past, unsafe source and unavailable feed, never published as data. Existing classic calendar/news routes preserved. 25/29 implemented, 23 deployed, two Batch 4 preview destinations. Next Data Products after acceptance; forward earnings/dividend collector coverage remains a separate data acquisition task. No new collectors or resources. Latest CI and screenshots pending.
