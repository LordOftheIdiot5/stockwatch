# CF-M03 — official small-source collector migration candidate
Canonical work package: docs/NORDL-CLOUDFLARE-RUNTIME-MIGRATION.md (CF-M03 official small collectors). The ongoing watchdog deployment/runtime trial is still CF-M02 in that canonical plan; local operational checkpoint labels do not supersede it.
 
## World Bank port throughput
Source: https://data.worldbank.org/indicator/IS.SHP.GOOD.TU and https://databank.worldbank.org/metadataglossary/world-development-indicators/series/IS.SHP.GOOD.TU, checked 2026-12-08: CC BY 4.0, UNCTAD origin, annual TEU, not freight rates; attribution required. Existing scripts/shipping_ports.py blob 3cabfc0d4d30d0c5ab14c7311fa0caaa115affc6 uses a bounded World Bank JSON request, 15 geographies, max 1.5 MB, existing retry behavior and previous snapshot fallback. Existing official-data workflow runs weekdays 04:40 UTC and also updates the dataset catalogue and Git/Pages. Do not remove its writer or change its schedule.
 
Baseline: existing data/shipping-ports.json blob 64ae2a43f99e4b715c50245f1637909e0386c6e1 generated 2026-12-08T04:54:36Z, status ok, 15 geographies, 225 observations, latest year 2024. The pure JS candidate reconstitutes source-like rows from this already normalized publication (NOT original World Bank response bytes). Actual baseline replay in a JS isolate passed 9 checks including exact values/dates and counts, duplicate handling, sparse/pagination failure, invalid row filtering and row limit. No extra provider calls or data acquisition. No integration with any Worker. 
Run from repo root against current compatible snapshot:
```sh
node --input-type=module -e "import fs from 'node:fs'; import {verifyPortReplay} from './deploy/cloudflare-migration/port-throughput-replay.mjs'; console.log(JSON.stringify(verifyPortReplay(JSON.parse(fs.readFileSync('data/shipping-ports.json','utf8')))))"
```
For exact historical reproduction obtain the pinned Git blob above. This is projection replay, not raw-response, Node/workerd or live acceptance. Candidate intentionally fails closed on conflicting duplicates, rejects boolean/hex values and years outside request bounds. Python rounds to three decimals; candidate does not yet round raw values. Do not treat this as an exact substitute for Python on arbitrary input.
 
## Next gates
1. Capture actual permitted raw API response once under an approved bounded test; compare both parsers against identical bytes including metadata, exact decimals, dates, source labels and changes. Review rounding, sparse partial response and last-known-good merge, monotonic dates, request timeout and byte limit, source provenance and attribution. Do not label unchanged annual data as new observations.
2. Isolated workerd fixture acceptance; no provider contact on scheduled replay. Establish existing runtime ownership and actual billing headroom before selecting storage/serving binding.
3. Preserve existing source identity, schema, catalogue contract, historic snapshots and public routes. Plan a change-aware writer and immutable receipt/readback on existing R2/D1 only if justified; do not introduce a second active writer. No new resource, cron or provider subscription.
4. Only after owner-approved staged live parity and rollback, replace that single collector's GitHub step. Keep bulk UNCTAD parsing, browser tests, archive compatibility and independent acceptance in GitHub until separately proven.
5. The existing Energy watchdog remains isolated. No shadow trial flag or schedule has been changed in this candidate.
