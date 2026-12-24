"""End-of-day closes from the Zagreb Stock Exchange for tracked XZAG listings no other source prices.

The exchange's own website serves each security's daily trading history by ISIN as JSON, with no key
(owner data-rights decision, 19 Dec 2026: collected data usable with attribution). Plain requests with
Stockwatch's own user agent; no browser headers. One request per listing: the last two weeks of
daily rows. Only continuous-trading equity rows count (block trades are ignored); the close is the
exchange's last price for the day. Prices are in euro (Croatia adopted the euro on 1 Jan 2023).

Targets are chosen at run time: tracked XZAG listings with an ISIN and no price from another source.
A listing whose request fails keeps its previous row for up to 30 days.

    python scripts/croatia_closes.py --write
"""
from __future__ import annotations

import argparse
import json
import re
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/croatia-closes-v1.json"
URL = "https://zse.hr/json/securityHistory/{isin}/{start}/{end}/en"
PAGE = "https://zse.hr/en/papir/310?isin={isin}"
AGENT = "Nordl Stockwatch (+https://stocks.nordl.dev/)"
MICS = {"XZAG"}
RETAIN_DAYS = 30
NOTICE = ("Closing (last) price for the date shown, from the Zagreb Stock Exchange (source: Zagreb Stock Exchange). "
          "Collected once a day for Croatian listings no other Stockwatch source prices. Not a live quote.")


def targets(inventory: dict[str, dict], registry: dict[str, dict], priced: set[str]) -> list[dict]:
    out = []
    for lid, r in sorted(inventory.items()):
        if lid in priced or r.get("mic") not in MICS:
            continue
        isin = r.get("isin") or (registry.get(lid) or {}).get("isin")
        if isin and re.fullmatch(r"HR[A-Z0-9]{9}[0-9]", isin):
            out.append({"listingId": lid, "mic": r["mic"], "isin": isin})
    return out


def fetch(isin: str, today: date) -> dict:
    url = URL.format(isin=isin, start=(today - timedelta(days=14)).isoformat(), end=today.isoformat())
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError("response size")
    return json.loads(raw)


def parse(doc: dict, today: date) -> list[dict]:
    rows, seen = [], set()
    if not isinstance(doc, dict) or doc.get("ErrMsg"):
        return []
    for b in doc.get("rows") or []:
        if not isinstance(b, dict) or b.get("trading_model_id") != "CT" or b.get("security_class_id") != "EQTY":
            continue
        try:
            day = date.fromisoformat(str(b["date_yyyy_MM_dd"]))
            o, h, lo, c = (float(b[k]) for k in ("open_price_n", "high_price_n", "low_price_n", "last_price_n"))
        except (KeyError, TypeError, ValueError):
            continue
        if day > today or day in seen or c <= 0 or not lo <= c <= h or not lo <= o <= h:
            continue
        seen.add(day)
        vol = b.get("volume_n")
        rows.append({"date": day.isoformat(), "open": o, "high": h, "low": lo, "close": c,
                     "volume": vol if isinstance(vol, (int, float)) else None})
    rows.sort(key=lambda r: r["date"], reverse=True)
    return rows


def collect(want: list[dict], today: date, fetcher=fetch, pause: float = 1.0) -> tuple[list[dict], list[str]]:
    rows, failed = [], []
    for t in want:
        try:
            got = parse(fetcher(t["isin"], today), today)
        except (urllib.error.URLError, ValueError, OSError):
            got = []
        time.sleep(pause)
        if not got:
            failed.append(t["listingId"])
            continue
        row = {"listingId": t["listingId"], "mic": t["mic"], "isin": t["isin"], "currency": "EUR", **got[0],
               "sourceUrl": PAGE.format(isin=t["isin"])}
        if len(got) > 1:
            row["previous"] = {"date": got[1]["date"], "close": got[1]["close"]}
            row["changePct"] = round((got[0]["close"] / got[1]["close"] - 1) * 100, 2)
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
    return {"schemaVersion": 1, "source": "Zagreb Stock Exchange", "sourceUrl": "https://zse.hr/", "notice": NOTICE,
            "generated": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "session": max((r["date"] for r in rows), default=None),
            "rows": rows, "coverage": {"listings": len(rows), "retained": sum(1 for r in rows if r.get("priceStatus") == "retained")}}


def priced_elsewhere(root: Path = ROOT) -> set[str]:
    from canada_closes import priced_elsewhere as base
    out = base(root)
    try:
        out |= {r["listingId"] for r in json.loads((root / "data/canada-closes-v1.json").read_text(encoding="utf-8")).get("rows", [])}
    except OSError:
        pass
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    from cboe_public import tracked
    from registry_isin import isin_map
    now = datetime.now(timezone.utc)
    want = targets(tracked(), isin_map(), priced_elsewhere())
    rows, failed = collect(want, now.date())
    previous = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else None
    doc = document(merge(rows, previous, failed, now.date()), now)
    print("CROATIA_CLOSES " + json.dumps({"targets": len(want), "priced": len(rows), "failed": failed}), flush=True)
    if args.write and doc["rows"]:
        OUT.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
