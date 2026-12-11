#!/usr/bin/env bash
# Review-only runner for existing CF-M03/M04 offline acceptance. No npm install, cloud access or dispatch.
set -euo pipefail
cd "$(dirname "$0")/../../.."
if ! node -e 'require.resolve("miniflare")' >/dev/null 2>&1; then
  echo 'BLOCKED: existing pinned Miniflare dependency unavailable; no SQLite fallback' >&2
  exit 78
fi
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
freeze=502546d31b41d8328e43271d6721ca61c3d8cb76
refresh=92d3ebf133aa1b78e643cb8d3ca602a94200b99a
materialize() {
  git show "$1:data/$2" > "$3"
  test "$(git hash-object "$3")" = "$4"
}
materialize "$freeze" listing-coverage-v1.json "$scratch/frozen.json" a5da83c0865c087ce484bcf92798161a1422b106
materialize "$refresh" listing-coverage-v1.json "$scratch/refresh.json" 09079f37136c6933f711eea3ac809480fff0dc8b
materialize "$freeze" grid-listing-expansion-v1.json "$scratch/grid.json" ac6eb3431c4f3bdd53e288329204232ee34bb6ad
node docs/research/a02-27-durable-archive/storage-native.cjs "$scratch/frozen.json" "$scratch/refresh.json" --miniflare
node docs/research/a02-28-archive-runtime/full-index-native.cjs "$scratch/frozen.json" "$scratch/refresh.json" --miniflare "$scratch/grid.json"
