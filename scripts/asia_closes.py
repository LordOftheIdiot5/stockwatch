"""End-of-day closes from Naver Finance for tracked Korean, Japanese and Chinese listings no other source prices.

Naver Finance's public stock API needs no key (owner data-rights decision, 19 Dec 2026: collected data
usable with attribution). Plain requests with Stockwatch's own user agent; no browser headers.
Two requests per listing: the stock's basic record, which must name the listing's own exchange
(KOSPI, KOSDAQ, Tokyo, Shanghai or Shenzhen) and currency, then the last two weeks of daily bars.

Targets are chosen at run time: tracked listings (reviewed inventory, grid expansion, onboarded
companies) on XKRX, XKOS, XTKS, XSHG or XSHE with no price from another source. A listing whose request fails
keeps its previous row for up to 30 days.

    python scripts/asia_closes.py --write
"""
from __future__ import annotations

import argparse
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/asia-closes-v1.json"
AGENT = "Nordl Stockwatch (+https://stocks.nordl.dev/)"
# MIC -> (Naver exchange code, currency, kind, ticker suffix)
VENUES = {"XKRX": ("KS", "KRW", "domestic", ""), "XKOS": ("KQ", "KRW", "domestic", ""),
          "XTKS": ("TYO", "JPY", "foreign", ".T"), "XSHG": ("SHH", "CNY", "foreign", ".SS"),
          "XSHE": ("SHZ", "CNY", "foreign", ".SZ")}
RETAIN_DAYS = 30
NOTICE = ("End-of-day close for the date shown, from Naver Finance (source: Naver Finance). Collected once a day "
          "for Korean, Japanese and Chinese listings no other Stockwatch source prices. Not a live quote.")


def code_of(lid: str, record: dict) -> str | None:
    sym = record.get("symbol")
    if not sym:
        m = re.fullmatch(r"(?:grid|ref):X[A-Z]{3}:([0-9A-Z]{4,6})", lid)
        sym = m[1] if m else None
    sym = (sym or "").split(".")[0].upper()
    return sym if re.fullmatch(r"[0-9A-Z]{4,6}", sym) else None


def targets(inventory: dict[str, dict], priced: set[str]) -> list[dict]:
    out = []
    for lid, r in sorted(inventory.items()):
        mic = r.get("mic")
        if lid in priced or mic not in VENUES:
            continue
        code = code_of(lid, r)
        if code:
            ex, ccy, kind, suffix = VENUES[mic]
            naver = code + suffix
            out.append({"listingId": lid, "mic": mic, "code": naver, "exchange": ex, "currency": ccy, "kind": kind})
    return out


def _get(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError("response size")
    return json.loads(raw)


def fetch(t: dict, today: date) -> tuple[dict, list]:
    q = urllib.parse.quote(t["code"])
    if t["kind"] == "domestic":
        basic = _get("https://m.stock.naver.com/api/stock/%s/basic" % q)
    else:
        basic = _get("https://api.stock.naver.com/stock/%s/basic" % q)
    span = urllib.parse.urlencode({"startDateTime": (today - timedelta(days=14)).strftime("%Y%m%d0000"),
                                   "endDateTime": today.strftime("%Y%m%d2359")})
    bars = _get("https://api.stock.naver.com/chart/%s/item/%s/day?%s" % (t["kind"], q, span))
    return basic, bars


def verified(basic: dict, t: dict) -> bool:
    if not isinstance(basic, dict):
        return False
    ex = (basic.get("stockExchangeType") or {}).get("code")
    if ex != t["exchange"]:
        return False
    if t["kind"] == "foreign":
        return (basic.get("currencyType") or {}).get("code") == t["currency"] and basic.get("reutersCode") == t["code"]
    return basic.get("itemCode") == t["code"]


def parse(bars: list, today: date) -> list[dict]:
    rows = []
    for b in bars if isinstance(bars, list) else []:
        try:
            day = datetime.strptime(str(b["localDate"]), "%Y%m%d").date()
            o, h, lo, c = (float(b[k]) for k in ("openPrice", "highPrice", "lowPrice", "closePrice"))
        except (KeyError, TypeError, ValueError):
            continue
        if day > today or c <= 0 or not lo <= c <= h or not lo <= o <= h:
            continue
        vol = b.get("accumulatedTradingVolume")
        rows.append({"date": day.isoformat(), "open": o, "high": h, "low": lo, "close": c,
                     "volume": vol if isinstance(vol, (int, float)) else None})
    rows.sort(key=lambda r: r["date"], reverse=True)
    return rows


def page_url(t: dict) -> str:
    if t["kind"] == "domestic":
        return "https://finance.naver.com/item/main.naver?code=" + t["code"]
    return "https://m.stock.naver.com/worldstock/stock/%s/total" % t["code"]


def collect(want: list[dict], today: date, fetcher=fetch, pause: float = 1.0) -> tuple[list[dict], list[str]]:
    rows, failed = [], []
    for t in want:
        try:
            basic, bars = fetcher(t, today)
            got = parse(bars, today) if verified(basic, t) else []
        except (urllib.error.URLError, ValueError, OSError):
            got = []
        time.sleep(pause)
        if not got:
            failed.append(t["listingId"])
            continue
        row = {"listingId": t["listingId"], "mic": t["mic"], "symbol": t["code"], "currency": t["currency"],
               **got[0], "sourceUrl": page_url(t)}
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
    return {"schemaVersion": 1, "source": "Naver Finance", "sourceUrl": "https://finance.naver.com/", "notice": NOTICE,
            "generated": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "session": max((r["date"] for r in rows), default=None),
            "rows": rows, "coverage": {"listings": len(rows), "retained": sum(1 for r in rows if r.get("priceStatus") == "retained")}}


def priced_elsewhere(root: Path = ROOT) -> set[str]:
    from us_closes import priced_elsewhere as base
    out = base(root)
    for name in ("us-closes-v1.json", "nordic-closes-v1.json"):
        try:
            out |= {r["listingId"] for r in json.loads((root / "data" / name).read_text(encoding="utf-8")).get("rows", [])}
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
    print("ASIA_CLOSES " + json.dumps({"targets": len(want), "priced": len(rows), "failed": failed}), flush=True)
    if args.write and doc["rows"]:
        OUT.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
