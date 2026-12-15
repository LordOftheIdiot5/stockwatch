"""C08 Fingrid permanent archive: content-addressed objects in the private R2 bucket, indexed in D1.

plan  : rebuild the objects from pinned public Energy blobs (git blob hash checked) and print the manifest.
        No credentials, no R2 or D1 calls.
write : owner-gated (manual dispatch on main, attempt 1, exact manifest SHA-256). Checks the D1 schema is
        'fingrid-indexed' BEFORE any write, then create-only R2 writes with full byte readback (existing
        verified_put), then D1 rows (ON CONFLICT DO NOTHING) with exact read-back, then the per-month
        completeness proof. Never overwrites, never retries automatically, never publishes.
delta : C08d daily append (scheduled 23:45 run, or manual dispatch, both only on main with the
        FINGRID_ARCHIVE_DELTAS switch 'on'). For the previous and current UTC month: read Energy main's
        file, rebuild the archived revision set from the verified R2 chain, and store only new revisions
        as one delta object chained on the tip. A changed or removed archived revision stops the run.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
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
    if d1.state() not in ("fingrid-indexed", "archive-indexed"):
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


# ---------------------------------------------------------------- C08d daily deltas

def scope_months(now):
    """Previous and current UTC month: the previous month can still receive late revisions on the 1st."""
    prev = (now.year - 1, 12) if now.month == 1 else (now.year, now.month - 1)
    return ["%04d-%02d" % prev, "%04d-%02d" % (now.year, now.month)]


def energy_head(run=subprocess.run):
    out = run(["git", "ls-remote", "https://github.com/" + ENERGY_REPO, "refs/heads/main"],
              capture_output=True, text=True, timeout=60, check=True).stdout.split()
    if len(out) != 2 or not HEX40.fullmatch(out[0]) or out[1] != "refs/heads/main":
        raise ValueError("Energy head")
    return out[0]


def read_head_month(commit, month, opener=urlopen):
    """(doc, blob) of Energy's month file at commit, or None when the month file does not exist yet."""
    url = "https://raw.githubusercontent.com/" + ENERGY_REPO + "/" + commit + "/" + source_path(month)
    try:
        with opener(url, timeout=60) as response:
            raw = response.read(MAX_SOURCE + 1)
    except HTTPError as exc:
        if exc.code == 404:
            return None
        raise
    if len(raw) > MAX_SOURCE:
        raise ValueError("source too large")
    return json.loads(raw), git_blob(raw)


def verified_chain(rows, month):
    """D1 rows for one month, ordered and checked: first has no previous, each links to the one before,
    totals are cumulative, a 'month' object can only be first."""
    chain = sorted(rows, key=lambda r: r["total_revisions"])
    total, prev = 0, None
    for i, r in enumerate(chain):
        if r["month"] != month or r["prev_sha"] != prev or r["total_revisions"] != total + r["revisions"]:
            raise ValueError("broken archive chain for " + month)
        if r["kind"] == "month" and i != 0:
            raise ValueError("month object not first in chain")
        if r["object_key"] != PREFIX + r["kind"] + "s/" + month + "/" + r["content_sha"] + ".json":
            raise ValueError("chain key")
        total, prev = r["total_revisions"], r["content_sha"]
    return chain


def archived_rows(chain, fetch):
    """Rebuild the archived rows from R2 bytes only; every object is size- and SHA-256-checked."""
    rows, prev = [], None
    for r in chain:
        raw = fetch(r["object_key"], r["byte_count"])
        if len(raw) != r["byte_count"] or hashlib.sha256(raw).hexdigest() != r["content_sha"]:
            raise ValueError("archived object mismatch")
        body = json.loads(raw)
        if body.get("month") != r["month"] or body.get("kind") != r["kind"] or body.get("prevSha") != prev:
            raise ValueError("archived object identity")
        if len(body["rows"]) != r["revisions"]:
            raise ValueError("archived object row count")
        rows.extend(body["rows"])
        prev = r["content_sha"]
    return rows


def plan_delta(month, commit, source, chain_rows, fetch):
    """One month: ('absent'|'unchanged'|'no-new-revisions', None) or ('append', (entry, raw, proof_set))."""
    if source is None:
        return "absent", None
    doc, blob = source
    chain = verified_chain(chain_rows, month)
    if chain and chain[-1]["source_blob"] == blob:
        return "unchanged", None
    current = validated_rows(doc, month)
    previous = archived_rows(chain, fetch)
    new = delta_rows(previous, current)
    if not new:
        return "no-new-revisions", None
    tip = chain[-1] if chain else None
    entry, raw = build_object("delta", month, new, {"commit": commit, "blob": blob},
                              prev_sha=tip["content_sha"] if tip else None,
                              prev_total=tip["total_revisions"] if tip else 0)
    return "append", (entry, raw, {r["revision"] for r in current})


def deltas_enabled(env):
    return (env.get("GITHUB_REF") == "refs/heads/main" and env.get("FINGRID_ARCHIVE_DELTAS") == "on"
            and env.get("C08_MODE") == "fingrid-delta"
            and env.get("GITHUB_EVENT_NAME") in ("schedule", "workflow_dispatch"))


def run_deltas(env, d1, storage, writer, fetcher, head=energy_head, read=read_head_month, now=None):
    """fetcher(client) -> fetch(key, max_bytes). d1 needs state(), month_rows(month), insert(), select()."""
    if not deltas_enabled(env):
        raise ValueError("C08d delta gate")
    if d1.state() not in ("fingrid-indexed", "archive-indexed"):
        raise ValueError("D1 schema is not fingrid-indexed")
    now = now or datetime.now(timezone.utc)
    commit = head()
    client = storage()
    fetch = fetcher(client)
    report = {"status": "deltas_verified", "energyCommit": commit, "months": {}, "publicPublication": False,
              "providerCalls": 0}
    for month in scope_months(now):
        source = read(commit, month)
        chain_rows = d1.month_rows(month)
        status, planned = plan_delta(month, commit, source, chain_rows, fetch)
        if status != "append":
            report["months"][month] = {"status": status}
            continue
        entry, raw, expected = planned
        stored = writer(client, raw, entry["key"], {"type": "fingrid-archive", "publicpublication": "false"},
                        "application/json")
        if stored not in ("created", "already_present"):
            raise ValueError("unknown storage outcome")
        # The tip must not have moved while we worked (runs are serialised; this is a second fence).
        if [r["content_sha"] for r in d1.month_rows(month)] != [r["content_sha"] for r in chain_rows]:
            raise ValueError("archive chain moved during run")
        row = d1_rows([entry], now.strftime("%Y-%m-%dT%H:%M:%S.") + "000Z")[0]
        d1.insert([row])
        back = {r[0]: r for r in d1.select([entry["sha"]])}
        if entry["sha"] not in back or list(back[entry["sha"]][:12]) != row[:12]:
            raise ValueError("D1 read-back mismatch")
        proof = {r["revision"] for r in archived_rows(verified_chain(d1.month_rows(month), month), fetch)}
        if proof != expected:
            raise ValueError("completeness proof failed for " + month)
        report["months"][month] = {"status": "appended", "key": entry["key"], "storage": stored,
                                   "revisions": entry["revisions"], "totalRevisions": entry["totalRevisions"],
                                   "bytes": entry["bytes"], "verifiedInR2": len(proof)}
    return report


def r2_fetcher(client):
    from private_r2_archive import BUCKET

    def fetch(key, max_bytes):
        body = client.get_object(Bucket=BUCKET, Key=key)["Body"]
        try:
            raw = body.read(max_bytes + 1)
        finally:
            body.close()
        if len(raw) > max_bytes:
            raise ValueError("archived object larger than indexed")
        return raw
    return fetch


class D1Index:
    """Existing CF01 D1 path: verified target name, distinct read/write tokens, bounded batches."""

    def __init__(self, env):
        from d1_archive_canary_cf01 import api, resolve, execute, q, classify_schema, ROOT, SCHEMA_QUERY
        self.q, self.classify, self.root, self.schema_query = q, classify_schema, ROOT, SCHEMA_QUERY
        account, ident, read_token, write_token = resolve(env, incremental=deltas_enabled(env))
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

    def month_rows(self, month):
        res = self.read([self.q(f"SELECT {COLS} FROM {TABLE} WHERE month=? ORDER BY total_revisions LIMIT 400", [month])])
        rows = res[0]["results"]
        if len(rows) >= 400:
            raise ValueError("unexpectedly long chain")
        return [{c: r[c] for c in COLS.split(",")} for r in rows]


def storage_client(env):
    from fingrid_c07_canary import storage_client as c07_client
    return c07_client(env)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("plan", "write", "delta"))
    args = parser.parse_args()
    try:
        if args.mode == "plan":
            manifest, manifest_sha, _, _ = plan()
            print(json.dumps({"manifestSha": manifest_sha, **manifest}, indent=1, sort_keys=True))
            return
        env = dict(os.environ)
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "deploy/cloudflare-migration"))
        from private_observation_archive import verified_put
        if args.mode == "delta":
            if not deltas_enabled(env):
                raise ValueError("C08d delta gate")
            result = run_deltas(env, D1Index(env), lambda: storage_client(env), verified_put, r2_fetcher)
            print("C08D " + json.dumps(result, sort_keys=True))
            return
        result = write(env, D1Index(env), lambda: storage_client(env), verified_put)
        print("C08 " + json.dumps(result, sort_keys=True))
    except Exception as exc:
        print("C08 stopped: " + type(exc).__name__ + ": " + str(exc)[:160]
              + "; do not retry a write without exact-key inspection")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
