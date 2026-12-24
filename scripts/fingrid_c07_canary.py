"""Exact one-object C07 canary adapter for the existing private archive workflow."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from urllib.request import urlopen

DIGEST = "0f69f7bae97806579ccc0b4aaa78385e5d507dc5ed5869a3137931e1dcec3985"
SIZE = 23192
BUCKET = "stockwatch-private-market-history"
KEY = "system/canary/fingrid/c07/" + DIGEST + ".json"
PINS = (
    ("7ec7c16d40fbe35b05b180ab06969ca1162c586c", "868c070d68e28e8cb47f409a3d61dd3c7e8c9c14"),
    ("af9a65e34cedd8fd18b0c8dbe39948c0cf276abf", "adcf5291e1061a7b0bd972fc7889811cdd2709c7"),
)


def approved(env):
    return (env.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
            and env.get("GITHUB_REF") == "refs/heads/main"
            and env.get("GITHUB_RUN_ATTEMPT") == "1"
            and env.get("C07_MODE") == "fingrid-c07"
            and env.get("C07_APPROVAL") == DIGEST)


def canonical(doc):
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def checked_payload(raw):
    if len(raw) != SIZE or hashlib.sha256(raw).hexdigest() != DIGEST:
        raise ValueError("C07 payload does not match owner digest")
    return raw


def delta_document(old, new):
    def index(doc):
        rows = doc["rows"]
        out = {r["revision"]: r for r in rows}
        if len(out) != len(rows):
            raise ValueError("duplicate revision")
        return out
    a, b = index(old), index(new)
    if any(b.get(k) != v for k, v in a.items()):
        raise ValueError("baseline changed")
    rows = [b[k] for k in b.keys() - a.keys()]
    rows.sort(key=lambda r: (r["datasetId"], r["time"], r["firstRetrievedAt"], r["revision"]))
    if (len(a), len(b), len(rows)) != (24499, 24579, 80):
        raise ValueError("unexpected retained scope")
    return {"schemaVersion": 1, "dataset": "fingrid", "observationDate": "2026-12-14",
            "license": "https://creativecommons.org/licenses/by/4.0/", "attribution": "Fingrid / data.fingrid.fi",
            "evidenceKind": "normalized_archive_revision", "publicPublication": False, "rows": rows}


def read_pin(pin):
    ref, blob = pin
    url = "https://raw.githubusercontent.com/LordOfTheIdiot5/energy/" + ref + "/data/observations/fingrid/2026-12.json"
    with urlopen(url, timeout=30) as response:
        raw = response.read(16 * 1024 * 1024 + 1)
    if len(raw) > 16 * 1024 * 1024 or hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() != blob:
        raise ValueError("pinned archive mismatch")
    return json.loads(raw)


def prepare(path):
    # No credentials are supplied to this workflow step; GitHub retained bytes only.
    raw = checked_payload(canonical(delta_document(*(read_pin(pin) for pin in PINS))))
    path.write_bytes(raw)


def write_once(path, env, client_factory, writer):
    if not approved(env):
        raise ValueError("C07 approval gate")
    raw = checked_payload(path.read_bytes())
    client = client_factory(env)
    status = writer(client, raw, KEY, {"type": "fingrid-canary", "publicpublication": "false"}, "application/json")
    if status not in ("created", "already_present"):
        raise ValueError("unknown storage outcome")
    return {"status": status, "sha256": DIGEST, "bytes": SIZE, "revisions": 80,
            "readbackVerified": True, "productionAdmission": False, "publicPublication": False,
            "baselineVerifiedInR2": False, "d1Writes": 0, "providerCalls": 0}


def storage_client(env):
    from private_r2_archive import storage_configuration
    import boto3
    from botocore.config import Config
    account = storage_configuration(env)
    return boto3.client("s3", endpoint_url="https://" + account + ".r2.cloudflarestorage.com",
                        region_name="auto", aws_access_key_id=env["STOCKWATCH_R2_ACCESS_KEY_ID"],
                        aws_secret_access_key=env["STOCKWATCH_R2_SECRET_ACCESS_KEY"],
                        config=Config(signature_version="s3v4", connect_timeout=10, read_timeout=30,
                                      retries={"total_max_attempts": 1}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prepare", "write"))
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    try:
        if not approved(os.environ):
            raise ValueError("C07 approval gate")
        if args.mode == "prepare":
            prepare(args.path)
            print("C07 prepared exact digest; no R2 calls")
        else:
            from private_observation_archive import verified_put
            print(json.dumps(write_once(args.path, os.environ, storage_client, verified_put), sort_keys=True))
    except Exception as exc:
        print("C07 stopped: " + type(exc).__name__ + "; do not retry a write without exact-key inspection")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
