# CF-M01 — isolated financial research staging candidate
Base: aced81779b028d26ec842e3eaa6b1d37a1b309a7. Source: accepted #529 head 354d32c84d4646990f453725ff6465f483fab8b2.
Projected 82 newly added research paths from the accepted branch, by exact Git blob identity. The four runtime/integration paths are explicitly held out. No existing base file changes, and no selected path matches the current public Pages manifest.
This branch is a **nonproduction staging candidate**; not authorized for merge or deployment. In particular, the current main-push Scan filter includes scripts/**, and Pages triggers on any main push. Simply removing the changed collector does not make merging into main offline. Do not disable existing schedules or use skip-CI as an operational control.
## Acceptance matrix
| Event | Current behavior | Required boundary before production |
|---|---|---|
| Non-main research branch | No main-push Scan or Pages trigger | Existing CI only; audit other workflows and actual branch runs |
| Main push of research files | Scan scripts match; Pages any main push | Hold pending tested trigger contract and owner approval |
| Main push of runtime collector | Scan and Pages reachable | Explicit runtime release gate |
| Scheduled Scan | Uses main runtime; no research branch checkout | Preserve current cron and runtime; test proposed checkout/permissions |
| Manual Scan/Pages | Existing workflow dispatch | Do not invoke; review branch restrictions and authorization |
| Pages build | Existing allowlist excludes projected research paths | Verify artifact parity and absence of research/private data |
## Next
Independently verify exact staged tree and all selected blob IDs; run offline shared Node tests and bounded Python fixtures only using retained data, without live source requests. Recheck actual workflow inventory/permissions before any changes to main triggers. Preserve full #529 as the separately accepted integration candidate, including the ingress protection. Collector parity is not part of this staged candidate.
No new workflow, provider, schedule, deployment, production data, source grant or spending.
