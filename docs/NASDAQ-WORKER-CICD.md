# Automatic Nasdaq Worker deployment

The two existing Workers are deployed by GitHub Actions from main, never from a developer's local branch. Pull requests run configuration, parser, reference, browser-policy tests and both Wrangler dry-run builds without Cloudflare deployment credentials. Main pushes changing Worker code/config or target mappings, and manual main-branch dispatches, run the same checks from a fresh main checkout, then deploy the exact tested SHA. Production runs serialize. Ordinary data refresh commits do not trigger deployment. The bundled coverage baseline is refreshed on deployment, not a live integrated count.

## One-time credentials

In repository Settings > Secrets and variables > Actions, set CLOUDFLARE_API_TOKEN to a dedicated account-scoped deployment token with permission to deploy the two existing Workers. Prefer Workers Editor scoped to the existing Workers if available. The workflow accepts CLOUDFLARE_ACCOUNT_ID from a repository secret or variable, or falls back to the existing STOCKWATCH_R2_ACCOUNT_ID for the same account. Verify this is the account owning the existing Nasdaq KV namespace and reference bucket. Do not copy the token into chat, source code, logs, or commit history. Existing R2 S3 access keys are not Workers deployment credentials.

Official guidance: https://developers.cloudflare.com/workers/ci-cd/external-cicd/github-actions/ and https://developers.cloudflare.com/workers/authorization/.

After adding the token, run Deploy Nasdaq Workers on main from Actions once. Subsequent relevant main pushes deploy automatically. No recurring PC operations, no additional Cloudflare cron, routes, paid services or new namespaces. The collector stays private and uses its existing Energy watchdog service binding and pause policy. The public display uses the existing workers.dev URL with previews disabled. Both Workers build before either is deployed. A deployment is not atomic across the two Workers; a failed deployment leaves its previous version, and a rerun uses current main. The live display check accepts the documented empty-snapshot HTTP 503 contract without pretending collection succeeded. Confirm actual fresh collection separately in private logs and current display timestamps.

## Recover a conflicted local checkout without discarding changes

Do not deploy from a folder with unresolved conflicts. Preserve the folder and any local changes; if a clean checkout is needed before CI credentials are available, create a separate detached worktree from origin/main (after git fetch origin main), or clone main into a different folder. Never reset --hard or overwrite a conflicted working tree to fix a deployment. GitHub CI removes the requirement for local checkout entirely.
