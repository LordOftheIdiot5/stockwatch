"""P01/B: permanent archive of the Crypto miner revenue candidate (nordl-crypto #93) in the private R2 bucket,
indexed in the shared D1 table nordl_archive_objects_v1 (docs/nordl-schema/0006_archive_objects.sql).

plan   : read every file of the pinned nordl-crypto commit straight from git objects (`git cat-file`, so the
         working tree and line endings cannot change a byte), check each git blob hash, re-verify the candidate
         against its own manifest (partition SHA-256, row counts, series totals, source CSV hashes) and print
         the object manifest. No credentials, no R2 or D1 calls.
write  : owner-gated (--approve with the exact MANIFEST_SHA below). Checks the D1 schema is 'archive-indexed'
         BEFORE any write; create-only R2 objects (an existing key must hold identical bytes) with full byte
         readback; D1 rows ON CONFLICT DO NOTHING with exact read-back; then the completeness proof rebuilt
         from the bytes read back out of R2. Never overwrites, never retries automatically, never publishes.
verify : read-only recovery check: every D1 row's object is read from R2, re-hashed and the candidate is
         rebuilt and re-verified from those bytes alone.

Runs from an operator machine with the owner's wrangler login (nordl-crypto is private, so GitHub runners of this
repository cannot read it). Use Node 22+ with wrangler@4.164.0 in node_modules or NODE_PATH. Usage:
  python scripts/mining_archive.py plan   --crypto D:/nordl/repos/nordl-crypto
  python scripts/mining_archive.py write  --crypto D:/nordl/repos/nordl-crypto --approve <MANIFEST_SHA>
  python scripts/mining_archive.py verify
"""
import argparse
import hashlib
import json
import re
import base64
from contextlib import contextmanager
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
DATASET = "crypto-mining-revenue"
SOURCE_REPO = "LordOfTheIdiot5/nordl-crypto"
# nordl-crypto main after #93 (owner 'Merge #93', 15 Dec 2026); the candidate folder is byte-identical to the
# expiring GitHub artifacts (run 47554527329 / artifacts 15946729920, 15947356248, 15988660574).
SOURCE_COMMIT = "08c585e620f5e31b728a3508bd57981f8392642b"
SOURCE_ROOT = "archive/mining-revenue/candidate-2026-12-06"
CANDIDATE_DATE = "2026-12-06"
LICENCE = ("Firsthand Bitcoin data terms (read 2026-12-15): free for any use including commercial; credit "
           "'Data: Firsthand Bitcoin' with a link; https://firsthandbitcoin.com/data/api")
TABLE = "nordl_archive_objects_v1"
COLS = ("dataset,content_sha,kind,period,name,object_key,byte_count,row_count,first_time,last_time,prev_sha,"
        "source_repo,source_commit,source_path,source_blob,licence,indexed_at")
NCOLS = len(COLS.split(","))
D1_NAME = "nordl-private-research-index"
BUCKET = "stockwatch-private-market-history"
D1_ID = "9a645cce-930c-4dfa-8db9-c674d9862e3b"
EXPECTED_FILES = 79          # 70 partitions + manifest, 5 source CSVs + report, README, zip checksums
EXPECTED_OBSERVATIONS = 25414
HEX40 = re.compile(r"[0-9a-f]{40}")
HEX64 = re.compile(r"[0-9a-f]{64}")
# Owner approves this exact value; it must also equal the manifest rebuilt from the pinned commit.
MANIFEST_SHA = "ce9d5c212023c6511db29f5aafd1bb3ccf367af9c3be3821d06b695037b3f18e"


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def canonical(doc):
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def rows_of(doc):
    if isinstance(doc, list):
        return doc
    for key in ("rows", "observations", "data"):
        if isinstance(doc, dict) and isinstance(doc.get(key), list):
            return doc[key]
    return []


def verify_candidate(files):
    """Same checks as nordl-crypto scripts/verify-mining-archive.py, on {relative path: bytes}."""
    man = json.loads(files["partitions/manifest.json"])
    problems, total, seen = [], 0, {"partitions/manifest.json"}
    for name, series in man["series"].items():
        n = 0
        for part in series["partitions"]:
            rel = "partitions/" + part["file"]
            seen.add(rel)
            raw = files.get(rel)
            if raw is None:
                problems.append("missing " + rel)
                continue
            if sha256(raw) != part["sha256"]:
                problems.append("sha256 mismatch " + rel)
            count = len(rows_of(json.loads(raw)))
            if count != part["count"]:
                problems.append("row count " + rel)
            n += count
        if n != series["count"]:
            problems.append("series total " + name)
        src = "source-run-%s/%s.csv" % (man["sourceRun"], name)
        if src not in files or sha256(files[src]) != series["sourceSha256"]:
            problems.append("source csv " + src)
        total += n
    if total != man["totalObservations"]:
        problems.append("total observations")
    stray = sorted(p for p in files if p.startswith("partitions/") and p not in seen)
    if stray:
        problems.append("unlisted partitions " + ",".join(stray[:3]))
    return total, problems


def classify(rel, raw, man):
    """kind, period, row_count, first_time, last_time for one candidate file."""
    p = PurePosixPath(rel)
    source_day = str(man["sourceCheckedAt"])[:10]
    if rel == "partitions/manifest.json":
        return "manifest", CANDIDATE_DATE, man["totalObservations"], None, None
    if p.parts[0] == "partitions":
        m = re.fullmatch(r"([A-Za-z]+)-(\d{4})\.json", p.name)
        if not m:
            raise ValueError("unexpected partition name " + rel)
        rows = rows_of(json.loads(raw))
        days = sorted(str(r[0]) for r in rows)
        return "partition", m.group(2), len(rows), days[0] if days else None, days[-1] if days else None
    if p.parts[0] == "source-run-%s" % man["sourceRun"]:
        if p.suffix == ".csv":
            return "source", source_day, None, None, None
        return "evidence", source_day, None, None, None
    if len(p.parts) == 1:
        return "evidence", CANDIDATE_DATE, None, None, None
    raise ValueError("unexpected file " + rel)


def build(files, blobs, commit=SOURCE_COMMIT):
    """files/blobs: {relative path: bytes / git blob hash}. Returns (manifest, manifest_sha)."""
    if not HEX40.fullmatch(commit):
        raise ValueError("commit")
    for rel, raw in files.items():
        if git_blob(raw) != blobs[rel]:
            raise ValueError("git blob mismatch " + rel)
    total, problems = verify_candidate(files)
    if problems:
        raise ValueError("candidate does not verify: " + "; ".join(problems[:4]))
    man = json.loads(files["partitions/manifest.json"])
    entries, shas = [], set()
    for rel in sorted(files):
        raw = files[rel]
        sha = sha256(raw)
        if sha in shas:
            raise ValueError("duplicate content " + rel)
        shas.add(sha)
        kind, period, rows, first, last = classify(rel, raw, man)
        ext = PurePosixPath(rel).suffix.lstrip(".") or "bin"
        entries.append({"sha": sha, "kind": kind, "period": period, "name": rel, "bytes": len(raw), "rows": rows,
                        "first": first, "last": last,
                        "key": "archive/%s/v1/%s/%s/%s.%s" % (DATASET, kind, period, sha, ext),
                        "sourcePath": SOURCE_ROOT + "/" + rel, "blob": blobs[rel]})
    manifest = {"scope": "p01-crypto-mining-revenue-baseline", "dataset": DATASET, "sourceRepo": SOURCE_REPO,
                "sourceCommit": commit, "observations": total, "objects": entries}
    return manifest, sha256(canonical(manifest))


def read_pinned(crypto, commit=SOURCE_COMMIT, run=subprocess.run):
    """Every file under SOURCE_ROOT at the pinned commit, read from git objects."""
    out = run(["git", "-C", str(crypto), "ls-tree", "-r", "-z", commit, "--", SOURCE_ROOT],
              capture_output=True, check=True).stdout.decode("utf-8")
    files, blobs = {}, {}
    for line in filter(None, out.split("\0")):
        meta, path = line.split("\t", 1)
        mode, kind, blob = meta.split()
        if kind != "blob" or mode != "100644" or not HEX40.fullmatch(blob):
            raise ValueError("unexpected tree entry " + path)
        rel = path[len(SOURCE_ROOT) + 1:]
        files[rel] = run(["git", "-C", str(crypto), "cat-file", "blob", blob], capture_output=True, check=True).stdout
        blobs[rel] = blob
    if len(files) != EXPECTED_FILES:
        raise ValueError("expected %d files, found %d" % (EXPECTED_FILES, len(files)))
    return files, blobs


def d1_rows(entries, indexed_at):
    return [[DATASET, e["sha"], e["kind"], e["period"], e["name"], e["key"], e["bytes"], e["rows"], e["first"],
             e["last"], None, SOURCE_REPO, SOURCE_COMMIT, e["sourcePath"], e["blob"], LICENCE, indexed_at]
            for e in entries]


def completeness(entries, payloads):
    """Rebuild the candidate from read-back bytes only and re-verify it."""
    files = {e["name"]: payloads[e["sha"]] for e in entries}
    total, problems = verify_candidate(files)
    if problems or total != EXPECTED_OBSERVATIONS:
        raise ValueError("completeness proof failed: %s" % "; ".join(problems[:4]))
    return total


def write(approval, d1, storage, files, blobs, now=None, expected_sha=None):
    """d1: state(), insert(rows), select(). storage: put_create_only(key, raw, ctype) -> created/already_present,
    get(key) -> bytes."""
    manifest, manifest_sha = build(files, blobs)
    expected_sha = MANIFEST_SHA if expected_sha is None else expected_sha
    if not (HEX64.fullmatch(approval or "") and approval == expected_sha == manifest_sha):
        raise ValueError("P01 approval gate")
    if d1.state() != "archive-indexed":
        raise ValueError("D1 schema is not archive-indexed; apply 0006 first")
    entries = manifest["objects"]
    statuses, payloads = {}, {}
    for e in entries:
        raw = files[e["name"]]
        ctype = {"json": "application/json", "csv": "text/csv", "md": "text/markdown"}.get(e["key"].rsplit(".", 1)[1], "text/plain")
        status = storage.put_create_only(e["key"], raw, ctype)
        if status not in ("created", "already_present"):
            raise ValueError("unknown storage outcome")
        back = storage.get(e["key"])
        if back != raw or sha256(back) != e["sha"]:
            raise ValueError("R2 read-back mismatch " + e["key"])
        statuses[e["sha"]], payloads[e["sha"]] = status, back
    indexed_at = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%S.") + "000Z"
    rows = d1_rows(entries, indexed_at)
    d1.insert(rows)
    back = {r[1]: list(r) for r in d1.select()}
    if set(back) != {e["sha"] for e in entries}:
        raise ValueError("D1 read-back: row set differs")
    for row in rows:
        if back[row[1]][:NCOLS - 1] != row[:NCOLS - 1]:
            raise ValueError("D1 read-back mismatch " + row[4])
    total = completeness(entries, payloads)
    created = sum(1 for s in statuses.values() if s == "created")
    return {"status": "archived_verified", "manifestSha": manifest_sha, "dataset": DATASET, "objects": len(entries),
            "created": created, "alreadyPresent": len(entries) - created, "bytes": sum(e["bytes"] for e in entries),
            "readbackVerified": True, "d1RowsVerified": len(rows), "observationsVerifiedFromR2": total,
            "publicPublication": False, "providerCalls": 0}


def recovery_check(d1, storage):
    """Read-only: rebuild the candidate from R2 using only the D1 index, re-verify everything."""
    rows = d1.select()
    if len(rows) != EXPECTED_FILES:
        raise ValueError("expected %d D1 rows, found %d" % (EXPECTED_FILES, len(rows)))
    entries, payloads = [], {}
    for r in rows:
        raw = storage.get(r[5])
        if sha256(raw) != r[1] or len(raw) != r[6] or git_blob(raw) != r[14]:
            raise ValueError("R2 object does not match its index row " + r[4])
        entries.append({"sha": r[1], "name": r[4]})
        payloads[r[1]] = raw
    return {"status": "recovery_verified", "objects": len(rows), "observations": completeness(entries, payloads),
            "writes": 0}


# ---------------------------------------------------------------- operator adapters (wrangler, owner login)

@contextmanager
def bindings(writable=False):
    """Use pinned Wrangler from node_modules or NODE_PATH. No token export, listeners or persistent local data."""
    config = {"name": "nordl-archive-local", "compatibility_date": "2026-11-20",
              "workers_dev": False, "preview_urls": False,
              "r2_buckets": [{"binding": "ARCHIVE", "bucket_name": BUCKET, "remote": True}],
              "d1_databases": [{"binding": "INDEX", "database_name": D1_NAME, "database_id": D1_ID, "remote": True}]}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "wrangler.json"
        path.write_bytes(canonical(config))
        args = ["node", str(ROOT / "scripts/mining_bindings.cjs"), str(path), "write" if writable else "read"]
        with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
            def request(op, **params):
                child.stdin.write(canonical({"op": op, **params}) + b"\n")
                child.stdin.flush()
                for line in child.stdout:
                    if line.startswith(b"P01 "):
                        return json.loads(line[4:])
                raise RuntimeError("binding failed during " + op)
            try:
                yield request
            finally:
                child.stdin.close()
                try:
                    child.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    child.kill()
            if child.returncode:
                raise RuntimeError("binding did not close cleanly")


class D1:
    def __init__(self, request):
        self.request = request

    def query(self, sql, params=()):
        return self.request("sql", sql=sql, params=list(params))

    def state(self):
        sys.path.insert(0, str(ROOT / "deploy/cloudflare-migration"))
        from schema_guard import classify as classify_schema, QUERY
        return classify_schema(self.query(QUERY), ROOT)

    def insert(self, rows):
        payload = json.dumps(rows, separators=(",", ":"), ensure_ascii=False)
        expr = ",".join("json_extract(value,'$[%d]')" % i for i in range(NCOLS))
        self.query("INSERT INTO %s (%s) SELECT %s FROM json_each(?) WHERE true "
                   "ON CONFLICT(dataset,content_sha) DO NOTHING;" % (TABLE, COLS, expr), [payload])

    def select(self):
        res = self.query("SELECT %s FROM %s WHERE dataset='%s' ORDER BY name LIMIT 500;" % (COLS, TABLE, DATASET))
        return [tuple(r[c] for c in COLS.split(",")) for r in res]


class R2:
    def __init__(self, request):
        self.request = request

    def get(self, key):
        return base64.b64decode(self.request("get", key=key), validate=True)

    def put_create_only(self, key, raw, ctype):
        created = self.request("create", key=key, data=base64.b64encode(raw).decode("ascii"), ctype=ctype)
        if created is True:
            return "created"
        if created is not False or self.get(key) != raw:
            raise ValueError("different bytes already at " + key + "; stop and inspect")
        return "already_present"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=("plan", "write", "verify"))
    ap.add_argument("--crypto", help="local nordl-crypto clone containing the pinned commit")
    ap.add_argument("--approve", default="")
    a = ap.parse_args()
    try:
        if a.mode == "verify":
            with bindings() as request:
                result = recovery_check(D1(request), R2(request))
            print("P01 " + json.dumps(result, sort_keys=True))
            return
        if not a.crypto:
            raise ValueError("--crypto is required")
        files, blobs = read_pinned(a.crypto)
        if a.mode == "plan":
            manifest, manifest_sha = build(files, blobs)
            print(json.dumps({"manifestSha": manifest_sha, "files": len(manifest["objects"]),
                              "bytes": sum(e["bytes"] for e in manifest["objects"]),
                              "observations": manifest["observations"], **manifest}, indent=1, sort_keys=True))
            return
        with bindings(writable=True) as request:
            result = write(a.approve, D1(request), R2(request), files, blobs)
        print("P01 " + json.dumps(result, sort_keys=True))
    except Exception as exc:
        print("P01 stopped: " + type(exc).__name__ + ": " + str(exc)[:200]
              + "; do not retry a write without exact-key inspection")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
