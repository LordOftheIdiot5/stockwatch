"""End-of-day closes from Tiingo for tracked US listings that no other source prices.

Tiingo's free plan (owner decision 20 Dec 2026): about 1,000 requests a day and 500 symbols a
month. Two requests per listing: metadata, to check the ticker is listed on the listing's own
exchange, then the last two weeks of daily bars. The key is read from STOCKWATCH_TIINGO_API_KEY,
sent only in the Authorization header and never printed. Without a key the script does nothing.

Targets are chosen at run time: tracked listings (reviewed inventory, grid expansion, onboarded
companies) on NYSE, Nasdaq, NYSE American or NYSE Arca with no price from the hourly scan, Cboe
or Euronext. A listing whose request fails keeps its previous row for up to 30 days.

    STOCKWATCH_TIINGO_API_KEY=... python scripts/us_closes.py --write
"""
from __future__ import annotations

import argparse
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/us-closes-v1.json"
API = "https://api.tiingo.com/tiingo/daily/"
AGENT = "Nordl Stockwatch (+https://stocks.nordl.dev/)"
# Tiingo exchangeCode values accepted for each MIC.
EXCHANGES = {"XNYS": {"NYSE"}, "XNAS": {"NASDAQ"}, "XASE": {"NYSE MKT", "NYSE AMERICAN"}, "ARCX": {"NYSE ARCA"}}
RETAIN_DAYS = 30
NOTICE = ("End-of-day close for the date shown, from Tiingo (source: Tiingo). Collected once a day for US "
          "listings no other Stockwatch source prices. Not a live quote.")


def symbol_of(lid: str, record: dict) -> str | None:
    sym = record.get("symbol")
    if not sym:
        m = re.fullmatch(r"(?:grid|ref):X[A-Z]{3}:([A-Z0-9.\-]+)", lid)
        sym = m[1] if m else (lid if re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,9}", lid) else None)
    return sym.replace(".", "-").upper() if sym else None


def targets(inventory: dict[str, dict], priced: set[str]) -> list[dict]:
    out = []
    for lid, r in sorted(inventory.items()):
        if lid in priced or r.get("mic") not in EXCHANGES:
            continue
        sym = symbol_of(lid, r)
        if sym:
            out.append({"listingId": lid, "mic": r["mic"], "symbol": sym})
    return out


def _get(path: str, key: str, params: dict | None = None):
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Content-Type": "application/json",
                                               "Authorization": "Token " + key})
    with urllib.request.urlopen(req, timeout=30) as r:
        if r.status != 200:
            raise ValueError("HTTP status")
        raw = r.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError("response size")
    return json.loads(raw)


def fetch(symbol: str, key: str, today: date) -> tuple[dict, list[dict]]:
    meta = _get(urllib.parse.quote(symbol), key)
    bars = _get(urllib.parse.quote(symbol) + "/prices", key,
                {"startDate": (today - timedelta(days=14)).isoformat(), "endDate": today.isoformat()})
    return meta, bars


def parse(meta: dict, bars: list, mic: str, today: date) -> list[dict]:
    """Valid daily bars, newest first; [] if the ticker is not on the listing's exchange."""
    if not isinstance(meta, dict) or str(meta.get("exchangeCode", "")).upper() not in EXCHANGES[mic]:
        return []
    rows = []
    for b in bars if isinstance(bars, list) else []:
        try:
            day = datetime.fromisoformat(str(b["date"]).replace("Z", "+00:00")).date()
            o, h, lo, c = (float(b[k]) for k in ("open", "high", "low", "close"))
        except (KeyError, TypeError, ValueError):
            continue
        if day > today or c <= 0 or not lo <= c <= h or not lo <= o <= h:
            continue
        rows.append({"date": day.isoformat(), "open": o, "high": h, "low": lo, "close": c,
                     "volume": b.get("volume") if isinstance(b.get("volume"), (int, float)) else None})
    rows.sort(key=lambda r: r["date"], reverse=True)
    return rows


def collect(want: list[dict], key: str, today: date, fetcher=fetch, pause: float = 0.5) -> tuple[list[dict], list[str]]:
    rows, failed = [], []
    for t in want:
        try:
            meta, bars = fetcher(t["symbol"], key, today)
            got = parse(meta, bars, t["mic"], today)
        except (urllib.error.URLError, ValueError, OSError):
            got = []
        time.sleep(pause)
        if not got:
            failed.append(t["listingId"])
            continue
        last = got[0]
        row = {"listingId": t["listingId"], "mic": t["mic"], "symbol": t["symbol"], "currency": "USD", **last,
               "sourceUrl": "https://www.tiingo.com/" + t["symbol"].lower() + "/overview"}
        if len(got) > 1:
            row["previous"] = {"date": got[1]["date"], "close": got[1]["close"]}
            row["changePct"] = round((last["close"] / got[1]["close"] - 1) * 100, 2)
        rows.append(row)
    return rows, failed


def merge(new: list[dict], previous: dict | None, failed: list[str], today: date) -> list[dict]:
    by = {r["listingId"]: r for r in new}
    cutoff = (today - timedelta(days=RETAIN_DAYS)).isoformat()
    for r in (previous or {}).get("rows", []):
        if r["listingId"] in failed and r["listingId"] not in by and r.get("date", "") >= cutoff:
            by[r["listingId"]] = r | {"priceStatus": "retained"}
    return sorted(by.values(), key=lambda r: r["listingId"])


def document(rows: list[dict], now: datetime) -> dict:
    return {"schemaVersion": 1, "source": "Tiingo", "sourceUrl": "https://www.tiingo.com/", "notice": NOTICE,
            "generated": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "session": max((r["date"] for r in rows), default=None),
            "rows": rows, "coverage": {"listings": len(rows), "retained": sum(1 for r in rows if r.get("priceStatus") == "retained")}}


def priced_elsewhere(root: Path = ROOT) -> set[str]:
    from euronext_closes import priced_elsewhere as base
    out = base(root)
    try:
        eu = json.loads((root / "data/euronext-closes-v1.json").read_text(encoding="utf-8"))
        out |= {r["listingId"] for r in eu.get("rows", [])}
    except OSError:
        pass
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    key = os.environ.get("STOCKWATCH_TIINGO_API_KEY", "").strip()
    if not key:
        print("US_CLOSES {\"status\": \"not_configured\"}", flush=True)
        return
    from cboe_public import tracked
    now = datetime.now(timezone.utc)
    want = targets(tracked(), priced_elsewhere())
    rows, failed = collect(want, key, now.date())
    previous = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else None
    doc = document(merge(rows, previous, failed, now.date()), now)
    print("US_CLOSES " + json.dumps({"targets": len(want), "priced": len(rows), "failed": failed}), flush=True)
    if args.write and doc["rows"]:
        OUT.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
