"""End-of-day closes from EODHD for tracked Nasdaq Nordic listings that no other source prices.

EODHD's free plan (owner decision 20 Dec 2026): 20 API calls a day, one year of daily history. One
call returns a whole exchange's symbol list (with ISINs) and one call returns a listing's daily bars.
Symbols are matched by ISIN only and the matches are kept in data/eodhd-symbols-v1.json, so a
symbol list is fetched at most once a week per exchange, and only while a target is unmatched.
Each run spends at most CALL_BUDGET calls; listings with the oldest price go first, so with more
targets than calls every listing is refreshed in turn. A listing not refreshed keeps its last row
(up to 30 days).

The key is read from STOCKWATCH_EODHD_API_KEY. EODHD takes it only as a query parameter, so request
URLs are never printed or logged, and errors are reported without them. Without a key the script
does nothing.

    STOCKWATCH_EODHD_API_KEY=... python scripts/nordic_closes.py --write
"""
from __future__ import annotations

import argparse
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/nordic-closes-v1.json"
SYMBOLS = ROOT / "data/eodhd-symbols-v1.json"
API = "https://eodhd.com/api/"
AGENT = "Nordl Stockwatch (+https://stocks.nordl.dev/)"
# MIC -> (EODHD exchange code, trading currency). First North trades on the same EODHD exchanges.
EXCHANGES = {"XSTO": ("ST", "SEK"), "FNSE": ("ST", "SEK"), "XHEL": ("HE", "EUR"), "FNFI": ("HE", "EUR"),
             "XCSE": ("CO", "DKK"), "FNDK": ("CO", "DKK")}
CALL_BUDGET = 18          # of 20 a day, leaving room for a manual re-run
LIST_EVERY_DAYS = 7
RETAIN_DAYS = 30
NOTICE = ("End-of-day close for the date shown, from EODHD (source: EODHD). Collected once a day for Nasdaq "
          "Nordic listings no other Stockwatch source prices. Not a live quote.")


class OverLimit(Exception):
    """EODHD answered 402: the daily call limit is used up."""


def _get(path: str, key: str, params: dict):
    url = API + path + "?" + urllib.parse.urlencode({**params, "api_token": key, "fmt": "json"})
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read(64 * 1024 * 1024 + 1)
    except urllib.error.HTTPError as e:
        if e.code == 402:
            raise OverLimit() from None
        raise ValueError("HTTP %d" % e.code) from None
    except (urllib.error.URLError, OSError):
        raise ValueError("connection") from None
    if len(raw) > 64 * 1024 * 1024:
        raise ValueError("response size")
    return json.loads(raw)


def fetch_list(exchange: str, key: str) -> list:
    return _get("exchange-symbol-list/" + exchange, key, {})


def fetch_bars(code: str, key: str, today: date) -> list:
    return _get("eod/" + urllib.parse.quote(code), key,
                {"from": (today - timedelta(days=14)).isoformat(), "to": today.isoformat()})


def targets(inventory: dict[str, dict], registry: dict[str, dict], priced: set[str]) -> list[dict]:
    out = []
    for lid, r in sorted(inventory.items()):
        mic = r.get("mic")
        if lid in priced or mic not in EXCHANGES:
            continue
        isin = r.get("isin") or (registry.get(lid) or {}).get("isin")
        if isin:
            ex, ccy = EXCHANGES[mic]
            out.append({"listingId": lid, "mic": mic, "isin": isin, "exchange": ex, "currency": ccy})
    return out


def match(listing: list, want: list[dict], exchange: str) -> dict[str, str]:
    """listingId -> EODHD code, only where exactly one code on the exchange carries the ISIN and currency."""
    by_isin: dict[str, set[str]] = {}
    for s in listing if isinstance(listing, list) else []:
        if isinstance(s, dict) and s.get("Isin") and s.get("Code"):
            by_isin.setdefault((s["Isin"], s.get("Currency")), set()).add(s["Code"])
    out = {}
    for t in want:
        codes = by_isin.get((t["isin"], t["currency"]), set())
        if len(codes) == 1:
            out[t["listingId"]] = next(iter(codes)) + "." + exchange
    return out


def parse(bars: list, today: date) -> list[dict]:
    rows = []
    for b in bars if isinstance(bars, list) else []:
        try:
            day = date.fromisoformat(str(b["date"]))
            o, h, lo, c = (float(b[k]) for k in ("open", "high", "low", "close"))
        except (KeyError, TypeError, ValueError):
            continue
        if day > today or c <= 0 or not lo <= c <= h or not lo <= o <= h:
            continue
        rows.append({"date": day.isoformat(), "open": o, "high": h, "low": lo, "close": c,
                     "volume": b.get("volume") if isinstance(b.get("volume"), (int, float)) else None})
    rows.sort(key=lambda r: r["date"], reverse=True)
    return rows


def run(want: list[dict], symbols: dict, previous: dict | None, key: str, today: date,
        get_list=fetch_list, get_bars=fetch_bars, pause: float = 1.0) -> tuple[list[dict], dict, dict]:
    """Spend at most CALL_BUDGET calls. Returns (rows, updated symbols file, stats)."""
    symbols = {"exchanges": dict(symbols.get("exchanges", {})), "symbols": dict(symbols.get("symbols", {}))}
    calls, failed, stopped = 0, [], False
    cutoff = (today - timedelta(days=LIST_EVERY_DAYS)).isoformat()
    try:
        for ex in sorted({t["exchange"] for t in want if t["listingId"] not in symbols["symbols"]}):
            if symbols["exchanges"].get(ex, "") > cutoff or calls >= CALL_BUDGET:
                continue
            listing = get_list(ex, key)
            calls += 1
            symbols["exchanges"][ex] = today.isoformat()
            for lid, code in match(listing, [t for t in want if t["exchange"] == ex], ex).items():
                isin = next(t["isin"] for t in want if t["listingId"] == lid)
                symbols["symbols"][lid] = {"code": code, "isin": isin, "matched": today.isoformat()}
            time.sleep(pause)
    except (OverLimit, ValueError):
        stopped = True
    old = {r["listingId"]: r for r in (previous or {}).get("rows", [])}
    order = sorted((t for t in want if t["listingId"] in symbols["symbols"]),
                   key=lambda t: (old.get(t["listingId"], {}).get("date", ""), t["listingId"]))
    by = {}
    for t in order:
        if stopped or calls >= CALL_BUDGET:
            break
        code = symbols["symbols"][t["listingId"]]["code"]
        try:
            got = parse(get_bars(code, key, today), today)
        except OverLimit:
            break
        except ValueError:
            got = []
        calls += 1
        time.sleep(pause)
        if not got:
            failed.append(t["listingId"])
            continue
        row = {"listingId": t["listingId"], "mic": t["mic"], "isin": t["isin"], "symbol": code,
               "currency": t["currency"], **got[0], "sourceUrl": "https://eodhd.com/financial-summary/" + code}
        if len(got) > 1:
            row["previous"] = {"date": got[1]["date"], "close": got[1]["close"]}
            row["changePct"] = round((got[0]["close"] / got[1]["close"] - 1) * 100, 2)
        by[t["listingId"]] = row
    fresh = len(by)
    live = {t["listingId"] for t in want}
    keep = (today - timedelta(days=RETAIN_DAYS)).isoformat()
    for lid, r in old.items():
        if lid in live and lid not in by and r.get("date", "") >= keep:
            by[lid] = r | ({"priceStatus": "retained"} if lid in failed else {})
    stats = {"targets": len(want), "matched": sum(1 for t in want if t["listingId"] in symbols["symbols"]),
             "refreshed": fresh,
             "calls": calls, "failed": failed, "stoppedEarly": stopped}
    return sorted(by.values(), key=lambda r: r["listingId"]), symbols, stats


def document(rows: list[dict], now: datetime) -> dict:
    return {"schemaVersion": 1, "source": "EODHD", "sourceUrl": "https://eodhd.com/", "notice": NOTICE,
            "generated": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "session": max((r["date"] for r in rows), default=None),
            "rows": rows, "coverage": {"listings": len(rows), "retained": sum(1 for r in rows if r.get("priceStatus") == "retained")}}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    key = os.environ.get("STOCKWATCH_EODHD_API_KEY", "").strip()
    if not key:
        print("NORDIC_CLOSES {\"status\": \"not_configured\"}", flush=True)
        return
    from cboe_public import tracked
    from registry_isin import isin_map
    from us_closes import priced_elsewhere
    now = datetime.now(timezone.utc)
    want = targets(tracked(), isin_map(), priced_elsewhere())
    previous = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else None
    symbols = json.loads(SYMBOLS.read_text(encoding="utf-8")) if SYMBOLS.exists() else {}
    rows, symbols, stats = run(want, symbols, previous, key, now.date())
    print("NORDIC_CLOSES " + json.dumps(stats), flush=True)
    if args.write:
        SYMBOLS.write_text(json.dumps({"schemaVersion": 1, "source": "EODHD exchange symbol lists, matched by ISIN",
                                       **symbols}, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        if rows:
            OUT.write_text(json.dumps(document(rows, now), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
