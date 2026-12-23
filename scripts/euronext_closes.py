"""Official Euronext closing prices for tracked listings that no other source prices.

Source: Euronext's public historical-price download for one ISIN on one Euronext venue (Oslo Bors,
Euronext Expand and Growth Oslo, Paris, Amsterdam, Brussels, Lisbon, Milan). One request per
listing, latest two closing prices kept, never intraday ticks. Used under the owner's 19 Dec 2026
rule (collected data shown with attribution); Euronext is named as the source on every price.

Targets are chosen at run time: every tracked listing (reviewed inventory, grid expansion and
onboarded companies) on a Euronext venue with an exact ISIN (inventory, onboarding, or the
FIGI-verified data/registry-isin-v1.json) and no price from the hourly scan or Cboe.
A listing whose request fails keeps its previous row (with its own date) for up to 30 days.

    python scripts/euronext_closes.py --write
"""
from __future__ import annotations

import argparse
import json
import re
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

from exchange_identity import valid_isin

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/euronext-closes-v1.json"
URL = ("https://live.euronext.com/en/ajax/AwlHistoricalPrice/getFullDownloadAjax/{isin}-{mic}?format=csv"
       "&decimal_separator=.&date_form=d/m/Y&op=&adjusted=&base100=&startDate={start}&endDate={end}")
PAGE = "https://live.euronext.com/en/product/equities/{isin}-{mic}"
AGENT = "Nordl Stockwatch (+https://stocks.nordl.dev/)"
# Home currency of each venue's order book; FIRDS notional currency wins when known.
VENUES = {"XOSL": "NOK", "XOAS": "NOK", "MERK": "NOK", "XPAR": "EUR", "XAMS": "EUR", "XBRU": "EUR",
          "XLIS": "EUR", "XMIL": "EUR"}
# Registry listings carry Oslo Bors as MIC even when the share trades on Expand or Growth.
OSLO_SEGMENTS = ("XOSL", "XOAS", "MERK")
RETAIN_DAYS = 30
NOTICE = ("Official closing price from Euronext for the date shown (source: Euronext). Collected once a day for "
          "listings no other Stockwatch source prices. Not a live quote.")


def parse(text: str, isin: str) -> list[dict]:
    """Daily rows, newest first, from one Euronext historical CSV."""
    lines = [x.strip().lstrip("\ufeff") for x in text.splitlines() if x.strip()]
    if len(lines) < 4 or lines[2].strip('"') != isin or not lines[3].startswith("Date;"):
        raise ValueError("unexpected Euronext file")
    head = [h.strip('"') for h in lines[3].split(";")]
    if head[:6] != ["Date", "Open", "High", "Low", "Last", "Close"]:
        raise ValueError("unexpected Euronext columns")
    rows = []
    for line in lines[4:]:
        f = line.split(";")
        if len(f) < 6:
            continue
        try:
            day = datetime.strptime(f[0], "%d/%m/%Y").date()
            o, h, lo, c = (Decimal(f[i]) for i in (1, 2, 3, 5))
        except (ValueError, InvalidOperation):
            continue
        if c <= 0 or not lo <= c <= h or not lo <= o <= h:
            continue
        rows.append({"date": day.isoformat(), "open": float(o), "high": float(h), "low": float(lo), "close": float(c)})
    rows.sort(key=lambda r: r["date"], reverse=True)
    return rows


def fetch(isin: str, mic: str, today: date) -> list[dict]:
    url = URL.format(isin=isin, mic=mic, start=(today - timedelta(days=14)).isoformat(), end=today.isoformat())
    req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "text/csv"})
    with urllib.request.urlopen(req, timeout=30) as r:
        if r.status != 200:
            return []
        raw = r.read(512 * 1024 + 1)
    if len(raw) > 512 * 1024:
        raise ValueError("Euronext file size")
    try:
        return parse(raw.decode("utf-8-sig", "replace"), isin)
    except ValueError:
        return []


def targets(inventory: dict[str, dict], registry: dict[str, dict], priced: set[str]) -> list[dict]:
    out = []
    for lid, r in sorted(inventory.items()):
        if lid in priced:
            continue
        mic = r.get("mic")
        reg = registry.get(lid) or {}
        isin = r.get("isin") or reg.get("isin")
        if mic not in VENUES or not valid_isin(isin or ""):
            continue
        tries = OSLO_SEGMENTS if lid.startswith("registry:XOSL:") else (mic,)
        out.append({"listingId": lid, "isin": isin, "mics": list(tries), "currency": reg.get("currency")})
    return out


def collect(want: list[dict], today: date, fetcher=fetch, pause: float = 0.5) -> tuple[list[dict], list[str]]:
    rows, failed = [], []
    for t in want:
        got, mic = [], None
        for m in t["mics"]:
            try:
                got = fetcher(t["isin"], m, today)
            except Exception:  # network errors: keep the old row, try again tomorrow
                got = []
            time.sleep(pause)
            if got:
                mic = m
                break
        if not got or got[0]["date"] > today.isoformat():
            failed.append(t["listingId"])
            continue
        last = got[0]
        row = {"listingId": t["listingId"], "isin": t["isin"], "mic": mic,
               "currency": t.get("currency") or VENUES[mic], **last,
               "sourceUrl": PAGE.format(isin=t["isin"], mic=mic)}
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
    return {"schemaVersion": 1, "source": "Euronext", "sourceUrl": "https://live.euronext.com/",
            "notice": NOTICE, "generated": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "session": max((r["date"] for r in rows), default=None), "rows": rows,
            "coverage": {"listings": len(rows), "retained": sum(1 for r in rows if r.get("priceStatus") == "retained")}}


def priced_elsewhere(root: Path = ROOT) -> set[str]:
    out = set()
    signals = json.loads((root / "data/signals.json").read_text(encoding="utf-8"))
    out |= {c["ticker"] for c in signals.get("companies", []) if c.get("spark")}
    cboe = json.loads((root / "data/cboe-eod-closes-v1.json").read_text(encoding="utf-8"))
    out |= {r["listingId"] for r in cboe.get("rows", []) + cboe.get("retained", [])}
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
    print("EURONEXT_CLOSES " + json.dumps({"targets": len(want), "priced": len(rows), "failed": failed}), flush=True)
    if args.write and doc["rows"]:
        OUT.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
