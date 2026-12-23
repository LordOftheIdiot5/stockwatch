"""Official closing prices from NSE's daily file for tracked NSE listings no other source prices.

NSE publishes one public CSV per trading day with every equity's open, high, low, last and closing
price (sec_bhavdata_full_DDMMYYYY.csv on its archives host). No key (owner data-rights decision,
19 Dec 2026: collected data usable with attribution). Plain requests with Stockwatch's own user agent;
no browser headers. Each run reads the two most recent files, whatever the number of targets, and
matches listings by NSE symbol in the main equity series (EQ).

Targets are chosen at run time: tracked XNSE listings with no price from another source. A listing
missing from the latest file keeps its previous row for up to 30 days.

    python scripts/india_closes.py --write
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/india-closes-v1.json"
URL = "https://archives.nseindia.com/products/content/sec_bhavdata_full_{d:%d%m%Y}.csv"
AGENT = "Nordl Stockwatch (+https://stocks.nordl.dev/)"
MICS = {"XNSE"}
SERIES = "EQ"
RETAIN_DAYS = 30
LOOKBACK_DAYS = 10
NOTICE = ("Official closing price for the date shown, from NSE's daily market file (source: National Stock Exchange "
          "of India). Collected once a day for Indian listings no other Stockwatch source prices. Not a live quote.")


def symbol_of(lid: str, record: dict) -> str | None:
    sym = record.get("symbol")
    if not sym:
        m = re.fullmatch(r"(?:grid|ref):XNSE:([A-Z0-9&\-]+)", lid) or re.fullmatch(r"([A-Z0-9&\-]+)\.XNSE", lid)
        sym = m[1] if m else None
    sym = (sym or "").split(".")[0].upper()
    return sym if re.fullmatch(r"[A-Z0-9&\-]{1,20}", sym) else None


def targets(inventory: dict[str, dict], priced: set[str]) -> list[dict]:
    out = []
    for lid, r in sorted(inventory.items()):
        if lid in priced or r.get("mic") not in MICS:
            continue
        sym = symbol_of(lid, r)
        if sym:
            out.append({"listingId": lid, "mic": r["mic"], "symbol": sym})
    return out


def fetch(day: date) -> str | None:
    req = urllib.request.Request(URL.format(d=day), headers={"User-Agent": AGENT})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read(32 * 1024 * 1024 + 1)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    if len(raw) > 32 * 1024 * 1024:
        raise ValueError("response size")
    return raw.decode("utf-8", "replace")


def parse(text: str) -> tuple[date | None, dict[str, dict]]:
    """(session date, symbol -> bar) for the EQ series of one daily file."""
    rows, session = {}, None
    reader = csv.reader(io.StringIO(text))
    header = [h.strip().upper() for h in next(reader, [])]
    need = ("SYMBOL", "SERIES", "DATE1", "OPEN_PRICE", "HIGH_PRICE", "LOW_PRICE", "CLOSE_PRICE", "TTL_TRD_QNTY")
    if not all(k in header for k in need):
        raise ValueError("unexpected NSE file header")
    ix = {k: header.index(k) for k in need}
    for line in reader:
        if len(line) < len(header) or line[ix["SERIES"]].strip() != SERIES:
            continue
        try:
            day = datetime.strptime(line[ix["DATE1"]].strip(), "%d-%b-%Y").date()
            o, h, lo, c = (float(line[ix[k]]) for k in ("OPEN_PRICE", "HIGH_PRICE", "LOW_PRICE", "CLOSE_PRICE"))
            vol = float(line[ix["TTL_TRD_QNTY"]])
        except ValueError:
            continue
        if session and day != session:
            raise ValueError("mixed dates in NSE file")
        session = day
        if c > 0 and lo <= c <= h and lo <= o <= h:
            rows[line[ix["SYMBOL"]].strip()] = {"date": day.isoformat(), "open": o, "high": h, "low": lo, "close": c,
                                                "volume": vol}
    return session, rows


def latest_two(today: date, fetcher=fetch) -> list[dict[str, dict]]:
    """The two most recent daily files (newest first), parsed."""
    found = []
    for back in range(LOOKBACK_DAYS):
        day = today - timedelta(days=back)
        if day.weekday() >= 5:
            continue
        text = fetcher(day)
        if text:
            found.append(parse(text)[1])
            if len(found) == 2:
                break
    return found


def build(want: list[dict], files: list[dict[str, dict]]) -> tuple[list[dict], list[str]]:
    rows, failed = [], []
    last = files[0] if files else {}
    prev = files[1] if len(files) > 1 else {}
    for t in want:
        bar = last.get(t["symbol"])
        if not bar:
            failed.append(t["listingId"])
            continue
        row = {"listingId": t["listingId"], "mic": t["mic"], "symbol": t["symbol"], "currency": "INR", **bar,
               "sourceUrl": "https://www.nseindia.com/get-quotes/equity?symbol=" + t["symbol"]}
        before = prev.get(t["symbol"])
        if before and before["date"] < bar["date"]:
            row["previous"] = {"date": before["date"], "close": before["close"]}
            row["changePct"] = round((bar["close"] / before["close"] - 1) * 100, 2)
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
    return {"schemaVersion": 1, "source": "NSE", "sourceUrl": "https://www.nseindia.com/", "notice": NOTICE,
            "generated": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "session": max((r["date"] for r in rows), default=None),
            "rows": rows, "coverage": {"listings": len(rows), "retained": sum(1 for r in rows if r.get("priceStatus") == "retained")}}


def priced_elsewhere(root: Path = ROOT) -> set[str]:
    from croatia_closes import priced_elsewhere as base
    out = base(root)
    try:
        out |= {r["listingId"] for r in json.loads((root / "data/croatia-closes-v1.json").read_text(encoding="utf-8")).get("rows", [])}
    except OSError:
        pass
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    from cboe_public import tracked
    now = datetime.now(timezone.utc)
    want = targets(tracked(), priced_elsewhere())
    files = latest_two(now.date()) if want else []
    rows, failed = build(want, files)
    previous = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else None
    doc = document(merge(rows, previous, failed, now.date()), now)
    print("INDIA_CLOSES " + json.dumps({"targets": len(want), "files": len(files), "priced": len(rows), "failed": failed}),
          flush=True)
    if args.write and doc["rows"]:
        OUT.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
