# A03-10 M01/M02 interface coordination — no backend

A02-28 owns authentication, tenant/actor resolution and storage. A03 consumes only an authenticated, server-derived tenant view. Existing market workspace (`workspace-v2.html`), named local configurations (`workspaces-v59.js`) and N48 briefing generator remain unchanged. Customer template is deliberately unmounted; no /workspace/ route added to production/public manifest. Existing scratch /control/ uses A02-27 exact operator contract.

## Customer contract requirements for A02 review

- Server-derived identity/tenant/role, scoped session and revocation, no tenant supplied by browser. Customer cannot reach operator approval or restricted data. Response no-store; no cross-tenant caching, no public route. No token in query, localStorage, screenshot or receipt.
- Follow/unfollow a canonical already-admitted company: preferences only. Request coverage: review request with duplicate semantics, never admission or collection. Save research/briefing preferences: no schedule or billing activation. No client-provided rights, keys, evidence or tenant overrides. Server revision/idempotency and verified outcome; show failure, conflict and retry without falsely claiming success.
- Server returns only authorized, approved public/customer observations, no restricted Sentinel records. Per-user saved state and tenant isolation must be tested by A02 native contract and A03 browser interaction; browser-local existing named workspaces are not customer account data.
- The included display model is a frontend presentation shape, not a wire schema or authorization source. No route names guessed. No action is enabled until exact A02 contract and lead review. Adapt the shared view when A02 delivers the final signed projection and transport.

## Acceptance before mounting

Customer A/B separate tenants: follow existing listed/unlisted, repeat request, saved preferences reload, independent user state, revoked session denies, forged tenant/operator/CSRF denies, no new registry or collector tasks, no cached cross-tenant state, no restricted content. Desktop/mobile light/dark; existing navigation unchanged. No payment or billing integration.
