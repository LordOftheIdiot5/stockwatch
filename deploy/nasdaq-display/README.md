# Standalone Nasdaq display fallback

As of 2026-12-01 GitHub-hosted Linux timed out and Windows received an HTTP error. Do not retry denied or throttled requests. The free website display scope is active; no price archive or API export. This separate Worker is an independent network environment; official-source connectivity and CPU limits are **not verified**. It uses 24 mapped instruments, market-specific HTML paths, sequential requests, a five-minute edge cache, and stops on denial/throttling or connection failures. No credentials, storage bindings, custom domains or existing Worker changes.

From the repository root on branch fix/nasdaq-working-delayed-display, authenticated Cloudflare CLI:

```powershell
npx wrangler@4.164.0 deploy --config deploy/nasdaq-display/wrangler.toml
````

Open the exact deployed workers.dev URL plus /XHEL, /XCSE and /XSTO. Require positive observation counts and real trade timestamps before integrating it with stocks.nordl.dev. A 503 or zero count is not success. If access is denied, stop and request a supported machine-readable source from Nasdaq. No paid plan assumed or enabled. Unit tests: node --test deploy/nasdaq-display/nasdaq-display.test.mjs. Stora Enso A Helsinki remains outside this set pending exact mapping.
