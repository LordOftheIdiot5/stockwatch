# Intelligence map (Stockwatch)

V13 Nordl intelligence map (package `Nordl-Map-V13-Preview.zip`, SHA256
`43144bb77a320b8add4f7959c3f26d549cf8ba32fc6c6ee3fea7f6948c7a665e`, stockwatch#534 MC-71), built by
`scripts/prepare_intelligence_map.py`.

- `/intelligence-map/`: the full workspace, in the menu as **Intelligence map**.
- `globe.html`: the **Globe** view on the Today page. The earlier Europe map (30-session replay, 2σ
  pulses, news rings) is still there as **Market moves · Europe**.
- `live.js`, `map.js` and `globe.js` are the same files on nordl.dev. `live.js`'s `NORDL_PRICE_RECORD` matches a scan
  ticker (`NVDA`) to its listing (`listing:XNAS:NVDA`) only when exchange, ticker ending and currency agree;
  `scripts/map-prices.test.mjs` fails, with the names, when a published price reaches no company.
- `live.js` reads this site's own data before the renderer starts:
  - `data/signals.json` gives dated closes from the hourly scan (a price saved by an earlier scan keeps its own date; from another day it is shown as the last saved price, without a change), which replace the
    snapshot quotes;
  - `data/onboarding-registry.json` gives every enabled company admitted through onboarding. A new
    admission appears after the next hourly scan, with no deploy. Placement uses the exchange only;
    unlisted companies are listed as "Unlocated". No coordinates, relationships or prices are invented.
  - If a file cannot be read, the snapshot is kept for that part and the source notes say so.
- `map.js` is the package renderer plus the hooks marked "Nordl production hooks", and the two snapshot
  date labels now use each quote's own date. Every other renderer file is byte-identical to the
  package's SHA256SUMS.

- `oil-layer.js` (full workspace only, maintained here like `live.js`) reads Nordl Energy's public
  `https://energy.nordl.dev/data/oil-summary-v1.json`. It draws tanker transits through ten chokepoints and
  exports from the Gulf and bypass terminals (IMF PortWatch, AIS-based estimates, about a week behind) on the
  flat atlas, at PortWatch's own published positions, and adds an "Oil routes" panel with EIA Brent and WTI. No
  company is linked to a route: the only link to companies is the existing "Energy producers" sector filter.
  If the file cannot be read, the layer stays off and the panel says so.

Still from the V13 snapshot: documented relationships (34), mineral features, facilities and briefing
activity. Connecting them to live sources is follow-up work.

Check: `.github/workflows/intelligence-map.yml` (`scripts/intelligence-map-browser.cjs`).
