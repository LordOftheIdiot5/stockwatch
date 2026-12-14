"""C08 Fingrid permanent archive: content-addressed objects in the private R2 bucket, indexed in D1.

plan  : rebuild the objects from pinned public Energy blobs (git blob hash checked) and print the manifest.
        No credentials, no R2 or D1 calls.
write : owner-gated (manual dispatch on main, attempt 1, exact manifest SHA-256). Checks the D1 schema is
        'fingrid-indexed' BEFORE any write, then create-only R2 writes with full byte readback (existing
        verified_put), then D1 rows (ON CONFLICT DO NOTHING) with exact read-back, then the per-month
        completeness proof. Never overwrites, never retries automatically, never publishes.
"""
import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen

PREFIX = "archive/fingrid/v1/"
ENERGY_REPO = "LordOfTheIdiot5/energy"
LICENSE = "https://creativecommons.org/licenses/by/4.0/"
ATTRIBUTION = "Fingrid / data.fingrid.fi"
TABLE = "nordl_fingrid_archive_objects_v1"
COLS = ("content_sha,kind,month,object_key,revisions,total_revisions,byte_count,first_time,last_time,"
        "prev_sha,source_commit,source_blob,indexed_at")
ROW_KEYS = {"id", "datasetId", "name", "unit", "time", "endTime", "value", "revision", "firstRetrievedAt"}
MAX_SOURCE = 64 * 1024 * 1024
HEX64 = re.compile(r"[0-9a-f]{64}")
HEX40 = re.compile(r"[0-9a-f]{40}")

# Baseline pins (Energy main 87ca3f50, 2026-12-14). 2026-11 is closed: unchanged since 2026-12-01 10:47 UTC.
PINS = (
    {"month": "2026-11", "kind": "month", "commit": "87ca3f506449727098ba9e26045657fcd12e59df",
     "blob": "93274141a9f0fd2405430909e99fca008a5d3011"},
    {"month": "2026-12", "kind": "delta", "commit": "87ca3f506449727098ba9e26045657fcd12e59df",
     "blob": "adce6807f2da5568c746ed6f597356b1b33fad61"},
)
# Owner approves this exact value at dispatch; it must also equal the manifest rebuilt from PINS.
MANIFEST_SHA = "854808b70b2b0d60db4628bd4b3c502823e0925b8782b0e22486c917b821858e"


def canonical(doc):
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def source_path(month):
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
        raise ValueError("month")
    return "data/observations/fingrid/" + month + ".json"


def read_pin(pin, opener=urlopen):
    if not HEX40.fullmatch(pin["commit"]) or not HEX40.fullmatch(pin["blob"]):
        raise ValueError("pin format")
    url = "https://raw.githubusercontent.com/" + ENERGY_REPO + "/" + pin["commit"] + "/" + source_path(pin["month"])
    with opener(url, timeout=60) as response:
        raw = response.read(MAX_SOURCE + 1)
    if len(raw) > MAX_SOURCE or git_blob(raw) != pin["blob"]:
        raise ValueError("pinned Energy archive mismatch")
    return json.loads(raw)


def validated_rows(doc, month):
    if doc.get("provider") != "fingrid" or doc.get("license") != LICENSE or doc.get("month", month) != month:
        raise ValueError("source document identity")
    rows = doc.get("rows")
    if not isinstance(rows, list) or not rows:
        raise ValueError("no rows")
    seen = set()
    for r in rows:
        if not isinstance(r, dict) or not ROW_KEYS <= set(r):
            raise ValueError("row shape")
        if not HEX64.fullmatch(str(r["revision"])) or r["revision"] in seen:
            raise ValueError("duplicate or invalid revision")
        if not str(r["time"]).startswith(month + "-") or len(r["time"]) != 25:
            raise ValueError("row outside month")
        seen.add(r["revision"])
    return rows


def sort_rows(rows):
    return sorted(rows, key=lambda r: (r["datasetId"], r["time"], r["firstRetrievedAt"], r["revision"]))


def delta_rows(previous_rows, current_rows):
    """New revisions only. A changed or removed earlier revision stops everything (archive is append-only)."""
    old = {r["revision"]: r for r in previous_rows}
    new = {r["revision"]: r for r in current_rows}
    if len(old) != len(previous_rows) or len(new) != len(current_rows):
        raise ValueError("duplicate revision")
    if any(new.get(k) != v for k, v in old.items()):
        raise ValueError("earlier revision changed or removed")
    return [new[k] for k in new.keys() - old.keys()]


def build_object(kind, month, rows, pin, prev_sha=None, prev_total=0):
    if kind not in ("month", "delta") or (kind == "month" and prev_sha is not None):
        raise ValueError("kind")
    rows = sort_rows(rows)
    body = {"schemaVersion": 1, "dataset": "fingrid", "kind": kind, "month": month, "license": LICENSE,
            "attribution": ATTRIBUTION, "evidenceKind": "normalized_archive_revision", "publicPublication": False,
            "prevSha": prev_sha,
            "source": {"repo": ENERGY_REPO, "commit": pin["commit"], "path": source_path(month), "blob": pin["blob"]},
            "rows": rows}
    raw = canonical(body)
    sha = hashlib.sha256(raw).hexdigest()
    times = [r["time"] for r in rows]
    entry = {"sha": sha, "kind": kind, "month": month, "key": PREFIX + kind + "s/" + month + "/" + sha + ".json",
             "revisions": len(rows), "totalRevisions": prev_total + len(rows), "bytes": len(raw),
             "firstTime": min(times), "lastTime": max(times), "prevSha": prev_sha,
             "sourceCommit": pin["commit"], "sourceBlob": pin["blob"]}
    return entry, raw


def plan(read=read_pin, pins=PINS):
    """Baseline: one object per pinned month (closed month = 'month'; open month = first 'delta' of its chain)."""
    entries, payloads, sources = [], {}, {}
    for pin in pins:
        rows = validated_rows(read(pin), pin["month"])
        entry, raw = build_object(pin["kind"], pin["month"], rows, pin)
        entries.append(entry)
        payloads[entry["sha"]] = raw
        sources[pin["month"]] = {r["revision"] for r in rows}
    manifest = {"scope": "c08-fingrid-baseline", "bucketPrefix": PREFIX, "objects": entries}
    return manifest, hashlib.sha256(canonical(manifest)).hexdigest(), payloads, sources


def completeness(entries, payloads, sources):
    """Rebuild each month's revision set from the (read-back verified) object bytes and compare to the source."""
    proof = {}
    for month, expected in sources.items():
        got = set()
        for e in entries:
            if e["month"] == month:
                got |= {r["revision"] for r in json.loads(payloads[e["sha"]])["rows"]}
        if got != expected:
            raise ValueError("completeness proof failed for " + month)
        proof[month] = len(got)
    return proof


def approved(env, manifest_sha):
    return (env.get("GITHUB_EVENT_NAME") == "workflow_dispatch" and env.get("GITHUB_REF") == "refs/heads/main"
            and env.get("GITHUB_RUN_ATTEMPT") == "1" and env.get("C08_MODE") == "fingrid-c08"
            and HEX64.fullmatch(env.get("C08_APPROVAL", "")) is not None
            and env.get("C08_APPROVAL") == MANIFEST_SHA == manifest_sha)


def d1_rows(entries, indexed_at):
    return [[e["sha"], e["kind"], e["month"], e["key"], e["revisions"], e["totalRevisions"], e["bytes"],
             e["firstTime"], e["lastTime"], e["prevSha"], e["sourceCommit"], e["sourceBlob"], indexed_at]
            for e in entries]


def write(env, d1, storage, writer, read=read_pin, now=None, pins=PINS):
    """d1: object with state(), insert(rows), select(shas). storage: zero-arg factory for the R2 client."""
    manifest, manifest_sha, payloads, sources = plan(read, pins)
    if not approved(env, manifest_sha):
        raise ValueError("C08 approval gate")
    if d1.state() != "fingrid-indexed":
        raise ValueError("D1 schema is not fingrid-indexed; apply 0005 first")
    entries = manifest["objects"]
    client = storage()
    statuses = {}
    for e in entries:
        status = writer(client, payloads[e["sha"]], e["key"],
                        {"type": "fingrid-archive", "publicpublication": "false"}, "application/json")
        if status not in ("created", "already_present"):
            raise ValueError("unknown storage outcome")
        statuses[e["sha"]] = status
    indexed_at = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%S.") + "000Z"
    rows = d1_rows(entries, indexed_at)
    d1.insert(rows)
    back = {r[0]: r for r in d1.select([e["sha"] for e in entries])}
    for row in rows:
        if row[0] not in back or list(back[row[0]][:12]) != row[:12]:
            raise ValueError("D1 read-back mismatch")
    proof = completeness(entries, payloads, sources)
    return {"status": "archived_verified", "manifestSha": manifest_sha,
            "objects": [{"key": e["key"], "storage": statuses[e["sha"]], "bytes": e["bytes"],
                         "revisions": e["revisions"]} for e in entries],
            "readbackVerified": True, "d1RowsVerified": len(rows), "baselineVerifiedInR2": proof,
            "publicPublication": False, "providerCalls": 0}


class D1Index:
    """Existing CF01 D1 path: verified target name, distinct read/write tokens, bounded batches."""

    def __init__(self, env):
        from d1_archive_canary_cf01 import api, resolve, execute, q, classify_schema, ROOT, SCHEMA_QUERY
        self.q, self.classify, self.root, self.schema_query = q, classify_schema, ROOT, SCHEMA_QUERY
        account, ident, read_token, write_token = resolve(env)
        self.read = lambda queries: execute(api, account, ident, read_token, queries)
        self.mutate = lambda queries: execute(api, account, ident, write_token, queries)

    def state(self):
        return self.classify(self.read([self.q(self.schema_query)])[0]["results"], self.root)

    def insert(self, rows):
        expr = ",".join(f"json_extract(value,'$[{i}]')" for i in range(13))
        sql = f"INSERT INTO {TABLE} ({COLS}) SELECT {expr} FROM json_each(?) WHERE true ON CONFLICT(content_sha) DO NOTHING"
        self.mutate([self.q(sql, [json.dumps(rows, separators=(",", ":"))])])

    def select(self, shas):
        marks = ",".join("?" for _ in shas)
        res = self.read([self.q(f"SELECT {COLS} FROM {TABLE} WHERE content_sha IN ({marks}) ORDER BY month,total_revisions", list(shas))])
        return [tuple(r[c] for c in COLS.split(",")) for r in res[0]["results"]]


def storage_client(env):
    from fingrid_c07_canary import storage_client as c07_client
    return c07_client(env)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("plan", "write"))
    args = parser.parse_args()
    try:
        if args.mode == "plan":
            manifest, manifest_sha, _, _ = plan()
            print(json.dumps({"manifestSha": manifest_sha, **manifest}, indent=1, sort_keys=True))
            return
        env = dict(os.environ)
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "deploy/cloudflare-migration"))
        from private_observation_archive import verified_put
        result = write(env, D1Index(env), lambda: storage_client(env), verified_put)
        print("C08 " + json.dumps(result, sort_keys=True))
    except Exception as exc:
        print("C08 stopped: " + type(exc).__name__ + ": " + str(exc)[:160]
              + "; do not retry a write without exact-key inspection")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
