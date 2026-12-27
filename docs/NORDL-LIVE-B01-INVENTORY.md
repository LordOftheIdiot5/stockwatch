# Nordl Live (B01): collector and storage inventory, and source dispositions

Read-only reconciliation, 13 Dec 2026, against the owner-endorsed B01 handoff ("collect once, store once, reuse
everywhere"). Evidence: GitHub Actions run history, `nordl.dev/ops/scheduler/jobs.json` (41 jobs), the Cloudflare
account (Workers, cron triggers, R2, D1, KV) and the published JSON on each site. Nothing was started, changed or
activated to produce it.

## 1. How collection runs today

- **One scheduler.** The `nordl-scheduler` Worker (cron `*/5`) dispatches 41 GitHub workflows in stockwatch, energy,
  nordl.dev, nordl-crypto and nordl-sentinel, with dependencies (briefing → nordl.dev deploy → archive). New
  collectors must be added there, not as new GitHub crons.
- **Three Workers with their own crons** (pre-existing, outside the scheduler): `leivro-data-archive`
  (03:15, 06:15, 20:15), `nordl-data-refresh` (03:15, 06:15), `nordl-energy-watchdog` (every 15 min, health only).
- **Storage.** R2: `stockwatch-private-market-history`, `leivro-intelligence-archive`, `nordl-sentinel-ci-evidence`
  (+ CipherPost/LOTI buckets, unrelated). D1: `nordl-crypto-research` 65 MB, `leivro-ebay-deletion` 47 MB,
  `nordl-sentinel-research` 35 MB, `stockwatch-research` 6 MB, plus small private/preview indexes. KV:
  `NASDAQ_CURRENT`. Energy keeps its retained observations in git (`data/observations/…`), published by Pages.
- **Public projections** are static JSON on GitHub Pages with `Access-Control-Allow-Origin: *`
  (`stocks.nordl.dev/data/`, `energy.nordl.dev/data/`). B01 and the nordl.dev tiles read these; nothing collects twice.

## 2. Collector health (13 Dec 2026, latest run)

Healthy today: Stockwatch hourly scan, open data, briefing, onboarding suggestions, news archive recovery, private
exchange/observation archives, production health; Energy fetch (:07/:37), Fingrid, Nordic observations, US grid
collection; Crypto daily prices and stablecoin archive; Sentinel DOJ feed. (Crypto/Sentinel jobs were blocked by
GitHub billing until the owner fixed it on 13 Dec; reruns passed.)

| Needs attention | Cadence | State |
|---|---|---|
| stockwatch `euronext-reference-renewal.yml` | weekly Mon | failed 7 Dec, no success on record |
| energy `osm-odbl-archive.yml` | weekly Mon | failed 7 Dec, last success 30 Nov |
| nordl-crypto `alchemy-diagnostic.yml` | daily | failing (diagnostic, not a collector) |
| crypto + sentinel `private-recovery-backup.yml` | weekly Sun | failed 13 Dec during the billing block; next run 20 Dec |
| energy Pages deploy | per run | two "deployment timeout / try again later" on 13 Dec; data collected, next run published |
| Nasdaq Nordic collector | — | paused; 39 XSTO/XCSE/XHEL listings already have ISINs but no price until it is restarted (owner deploy) |
| Marketstack | — | free plan exhausted; paused until a paid plan (owner decision) |

Monthly jobs with no run yet in the window (not failures): energy census trade labels, transformer PPI, equipment
port imports; crypto licensed history; sentinel national statistics.

## 3. B01 candidate collectors: disposition

REUSE = already collected and published; EXTEND = add to an existing adapter; NEW = no adapter yet;
HOLD = blocked on rights, cost or a decision. Every NEW item needs the owner's OK before activation.

| ID | Candidate | Existing adapter / data | Disposition | Notes |
|---|---|---|---|---|
| B-C01 | NASA GIBS imagery | B01 page reads GIBS VIIRS Black Marble tiles at load | REUSE (runtime) | Public domain; no collector needed. Daily true-colour layers possible the same way. |
| B-C02 | CelesTrak orbital elements | none | NEW | Free, no key; small (GP JSON per group). Positions computed in the browser (SGP4). Store elements daily in R2. |
| B-C03 | Launch Library 2 | none | HOLD | Free tier 15 requests/h; check terms for redistribution and video. |
| B-C04 | NOAA SWPC space weather | none | NEW | Public domain JSON, no key, 5-min products. |
| B-C05 | USGS earthquakes | none | NEW | Public domain GeoJSON feeds, no key. |
| B-C06 | NASA EONET / FIRMS | none | NEW (EONET) / HOLD (FIRMS) | EONET no key; FIRMS needs a free MAP_KEY and has volume limits. |
| B-C07 | ENTSO-E | stockwatch `scripts/entsoe_open.py` → `entsoe-open.json` | EXTEND | Load forecast, flows, imbalance prices, transmission outages (stockwatch#561). Day-ahead prices, actual load, generation are not on the free re-use list. |
| B-C08 | AEMO (Australia) | none | HOLD | Copyright terms need review. |
| B-C09 | NESO (GB) | energy `gb_renewable_mix.py`, `gb-carbon-intensity-v1.json` (energy#165) | EXTEND | Plus Elexon fuel mix (`gb-fuel-mix-v1.json`). |
| B-C10 | EIA grid | energy `eia930_us_grid.py` (US completed-day) | EXTEND | Never label completed-day data live. |
| B-C11 | ONS (Brazil) | none | HOLD | Terms not reviewed. |
| B-C12 | OCCTO (Japan) | none | HOLD | Terms not reviewed. |
| B-C13 | Grid-India | none | HOLD | Terms not reviewed. |
| B-C14 | Weather / wind / irradiation | energy MET Norway weather (Nordic zones) | EXTEND (MET) / HOLD (Copernicus, Open-Meteo) | Open-Meteo free tier is non-commercial. |
| B-C15 | USGS minerals | stockwatch `free_research.py` (MCS 2026 inventory, CC0) | EXTEND | Import the CSV contents, not just the inventory. |
| B-C16 | British Geological Survey | none | HOLD | Licence to confirm. |
| B-C17 | World Bank Pink Sheet | stockwatch `free_research.py` (World Bank terms recorded) | EXTEND | Monthly prices, CC BY 4.0: fills metals/agri on a "monthly" label. |
| B-C18 | EIA commodities | stockwatch `economic_feeds.py` → `economic-feeds.json` | REUSE | Brent, WTI, Henry Hub, heating oil, gasoline (stockwatch#559). |
| B-C19 | UN Comtrade | stockwatch `free_research.py` (public preview endpoint) | EXTEND / HOLD | Preview limits; redistribution terms to check before publishing. |
| B-C20 | Nordl procurement | energy `ted-grid-procurement-n53.yml` | REUSE | Industrial orders/demand evidence. |

Also already published and reusable by B01: Statnett system overview, NVE reservoirs, Nordic day-ahead (Hva koster
strømmen, Energy-Charts open zones, Energi Data Service SE3), Fingrid 3-minute, Energinet, Ember, GIE gas storage,
Stockwatch daily scan, Cboe Europe end-of-day closes, Norges Bank/SSB (stockwatch#560), FRED, sanctions lists (Sentinel).

## 4. Gaps worth filling next (free, no key, clear terms)

1. USGS earthquakes + NOAA SWPC + NASA EONET: three tiny public-domain feeds that give the Earth scene real events.
2. CelesTrak elements: orbit tracks on the globe without per-second storage.
3. World Bank Pink Sheet monthly: metals and agriculture prices for the minerals board (dated monthly, not ticks).
4. ECB euro reference rates: daily FX for the markets board.
Live metal ticks and index levels (gold spot, LME, DAX, Nikkei) need paid licences and stay out.
