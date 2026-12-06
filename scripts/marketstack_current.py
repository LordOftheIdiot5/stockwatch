"""Daily Marketstack end-of-day prices for listings no other source covers.

Reads data/marketstack-targets-v1.json (symbols verified by probe), asks Marketstack once
(v2 eod/latest, <=100 symbols, about 22 requests a month on weekdays: inside the free plan),
validates every row against its target and publishes one private R2 object that the coverage
Worker reads. No timestamped history, no public file: the object is replaced each run.
"""
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
TARGETS = ROOT / "data" / "marketstack-targets-v1.json"
BASE = "https://api.marketstack.com/v2/eod/latest"
KEY = "marketstack-current/v1/latest.json"
SOURCE = "https://marketstack.com/"
MAX_AGE_DAYS = 6


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def load_targets(path=TARGETS):
    doc = json.loads(path.read_text(encoding="utf-8"))
    recs = doc.get("records")
    if doc.get("schemaVersion") != 1 or not isinstance(recs, list) or not 0 < len(recs) <= 100:
        raise ValueError("target file scope")
    ids, syms = set(), set()
    for r in recs:
        if not r.get("listingId") or not r.get("symbol") or r["listingId"] in ids or r["symbol"] in syms:
            raise ValueError("duplicate or empty target")
        ids.add(r["listingId"]); syms.add(r["symbol"])
    return recs


def fetch(symbols, key):
    query = urlencode({"access_key": key, "symbols": ",".join(symbols), "limit": 100})
    req = Request(BASE + "?" + query, headers={"Accept": "application/json", "User-Agent": "StockwatchResearch/1.0"})
    with build_opener(NoRedirect()).open(req, timeout=40) as response:
        raw = response.read(2_000_001)
    if len(raw) > 2_000_000:
        raise ValueError("response_limit")
    return json.loads(raw)


def validate(payload, targets, now):
    """Return eligible rows; any provider error or unknown schema yields nothing."""
    if not isinstance(payload, dict) or "error" in payload or not isinstance(payload.get("data"), list):
        return []
    by_symbol = {t["symbol"]: t for t in targets}
    seen, rows = set(), []
    for r in payload["data"]:
        if not isinstance(r, dict):
            continue
        t = by_symbol.get(r.get("symbol"))
        if not t or t["symbol"] in seen:
            continue
        close = r.get("close")
        if type(close) not in (int, float) or not math.isfinite(close) or close <= 0 or close > 1e12:
            continue
        try:
            day = datetime.fromisoformat(str(r.get("date", "")).replace("Z", "+00:00")).date()
        except ValueError:
            continue
        if day > now.date() or (now.date() - day) > timedelta(days=MAX_AGE_DAYS):
            continue
        cur = r.get("price_currency")
        seen.add(t["symbol"])
        rows.append({"listingId": t["listingId"], "symbol": t["symbol"], "mic": t["mic"], "date": day.isoformat(),
                     "close": format(close, ".10g"), "currency": cur if isinstance(cur, str) and len(cur) == 3 else None})
    return sorted(rows, key=lambda x: x["listingId"])


def snapshot(rows, now):
    if now.tzinfo is None or now.utcoffset() != timedelta(0):
        raise ValueError("UTC time required")
    return {"schemaVersion": 1, "source": "Marketstack", "sourceUrl": SOURCE, "scope": "eod_latest",
            "checkedAt": now.isoformat(), "rows": rows}


def publish(doc, env, client=None):
    if env.get("GITHUB_REF") != "refs/heads/main" or env.get("GITHUB_EVENT_NAME") not in {"push", "schedule", "workflow_dispatch"}:
        raise ValueError("trusted publication only")
    if not doc["rows"]:
        raise ValueError("empty eligible snapshot; existing current object unchanged")
    from private_r2_archive import BUCKET
    if client is None:
        from lseg_current_n75 import storage_client
        client = storage_client(env)
    raw = json.dumps(doc, separators=(",", ":"), sort_keys=True, allow_nan=False).encode()
    if not 0 < len(raw) <= 16384:
        raise ValueError("snapshot size")
    client.put_object(Bucket=BUCKET, Key=KEY, Body=raw, ContentType="application/json")
    body = client.get_object(Bucket=BUCKET, Key=KEY)["Body"]
    try:
        check = body.read(len(raw) + 1)
    finally:
        body.close()
    if check != raw:
        raise ValueError("readback mismatch")
    return {"rows": len(doc["rows"]), "snapshotReadback": True}


def main():
    key = os.environ.get("STOCKWATCH_MARKETSTACK_API_KEY", "").strip()
    if not key:
        print("MARKETSTACK_CURRENT skipped: no key"); return 0
    targets = load_targets()
    now = datetime.now(timezone.utc).replace(microsecond=0)
    rows = validate(fetch([t["symbol"] for t in targets], key), targets, now)
    doc = snapshot(rows, now)
    result = publish(doc, os.environ)
    dates = sorted({r["date"] for r in rows})
    print("MARKETSTACK_CURRENT " + json.dumps({"targets": len(targets), **result, "dates": dates}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
