"""End-of-day closes from TMX Money for tracked Toronto (TSX, TSX Venture) listings no other source prices.

TMX Group runs both exchanges; TMX Money's public quote service needs no key (owner data-rights
decision, 19 Dec 2026: collected data usable with attribution). Plain requests with Stockwatch's own
user agent; no browser headers. Two requests per listing: the quote record, which must name the
listing's own exchange, then the last two weeks of unadjusted daily bars.

Targets are chosen at run time: tracked listings (reviewed inventory, grid expansion, onboarded
companies) on XTSE or XTSX with no price from another source. A listing whose request fails keeps
its previous row for up to 30 days.

    python scripts/canada_closes.py --write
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
OUT = ROOT / "data/canada-closes-v1.json"
API = "https://app-money.tmx.com/graphql"
AGENT = "Nordl Stockwatch (+https://stocks.nordl.dev/)"
VENUES = {"XTSE": "TSX", "XTSX": "TSXV"}
RETAIN_DAYS = 30
NOTICE = ("End-of-day close for the date shown, from TMX Money (source: TMX Group). Collected once a day for "
          "Toronto listings no other Stockwatch source prices. Not a live quote.")
QUOTE = ("query getQuoteBySymbol($symbol: String, $locale: String) { getQuoteBySymbol(symbol: $symbol, "
         "locale: $locale) { symbol name exShortName } }")
HISTORY = ("query getCompanyPriceHistory($symbol: String!, $start: String, $end: String, $adjusted: Boolean, "
           "$adjustmentType: String, $unadjusted: Boolean) { getCompanyPriceHistory(symbol: $symbol, start: $start, "
           "end: $end, adjusted: $adjusted, adjustmentType: $adjustmentType, unadjusted: $unadjusted) "
           "{ datetime openPrice high low closePrice volume } }")


def symbol_of(lid: str, record: dict) -> str | None:
    sym = record.get("symbol")
    if not sym:
        m = re.fullmatch(r"(?:grid|ref):X[A-Z]{3}:([A-Z0-9.\-]+)", lid) or re.fullmatch(r"([A-Z0-9.\-]+)\.X[A-Z]{3}", lid)
        sym = m[1] if m else None
    sym = (sym or "").upper()
    return sym if re.fullmatch(r"[A-Z][A-Z0-9]{0,5}(?:\.[A-Z0-9]{1,3})?", sym) else None


def targets(inventory: dict[str, dict], priced: set[str]) -> list[dict]:
    out = []
    for lid, r in sorted(inventory.items()):
        mic = r.get("mic")
        if lid in priced or mic not in VENUES:
            continue
        sym = symbol_of(lid, r)
        if sym:
            out.append({"listingId": lid, "mic": mic, "symbol": sym, "exchange": VENUES[mic]})
    return out


def _post(name: str, query: str, variables: dict):
    body = json.dumps({"operationName": name, "variables": variables, "query": query}).encode()
    req = urllib.request.Request(API, data=body, headers={"User-Agent": AGENT, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError("response size")
    return (json.loads(raw).get("data") or {}).get(name)


def fetch(t: dict, today: date) -> tuple[dict, list]:
    quote = _post("getQuoteBySymbol", QUOTE, {"symbol": t["symbol"], "locale": "en"})
    bars = _post("getCompanyPriceHistory", HISTORY,
                 {"symbol": t["symbol"], "start": (today - timedelta(days=14)).isoformat(), "end": today.isoformat(),
                  "adjusted": False, "adjustmentType": None, "unadjusted": True})
    return quote, bars


def verified(quote: dict, t: dict) -> bool:
    return (isinstance(quote, dict) and str(quote.get("symbol", "")).upper() == t["symbol"]
            and quote.get("exShortName") == t["exchange"])


def parse(bars: list, today: date) -> list[dict]:
    rows = []
    for b in bars if isinstance(bars, list) else []:
        try:
            day = date.fromisoformat(str(b["datetime"])[:10])
            o, h, lo, c = (float(b[k]) for k in ("openPrice", "high", "low", "closePrice"))
        except (KeyError, TypeError, ValueError):
            continue
        if day > today or c <= 0 or not lo <= c <= h or not lo <= o <= h:
            continue
        vol = b.get("volume")
        rows.append({"date": day.isoformat(), "open": o, "high": h, "low": lo, "close": c,
                     "volume": vol if isinstance(vol, (int, float)) else None})
    rows.sort(key=lambda r: r["date"], reverse=True)
    return rows


def collect(want: list[dict], today: date, fetcher=fetch, pause: float = 1.0) -> tuple[list[dict], list[str]]:
    rows, failed = [], []
    for t in want:
        try:
            quote, bars = fetcher(t, today)
            got = parse(bars, today) if verified(quote, t) else []
        except (urllib.error.URLError, ValueError, OSError):
            got = []
        time.sleep(pause)
        if not got:
            failed.append(t["listingId"])
            continue
        row = {"listingId": t["listingId"], "mic": t["mic"], "symbol": t["symbol"], "currency": "CAD", **got[0],
               "sourceUrl": "https://money.tmx.com/en/quote/" + t["symbol"]}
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
    return {"schemaVersion": 1, "source": "TMX Money", "sourceUrl": "https://money.tmx.com/", "notice": NOTICE,
            "generated": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "session": max((r["date"] for r in rows), default=None),
            "rows": rows, "coverage": {"listings": len(rows), "retained": sum(1 for r in rows if r.get("priceStatus") == "retained")}}


def priced_elsewhere(root: Path = ROOT) -> set[str]:
    from asia_closes import priced_elsewhere as base
    out = base(root)
    try:
        out |= {r["listingId"] for r in json.loads((root / "data/asia-closes-v1.json").read_text(encoding="utf-8")).get("rows", [])}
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
    rows, failed = collect(want, now.date())
    previous = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else None
    doc = document(merge(rows, previous, failed, now.date()), now)
    print("CANADA_CLOSES " + json.dumps({"targets": len(want), "priced": len(rows), "failed": failed}), flush=True)
    if args.write and doc["rows"]:
        OUT.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
