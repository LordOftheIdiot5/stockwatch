"""End-of-day closes from EODHD for tracked Nasdaq Nordic listings that no other source prices.

EODHD's free plan (owner decision 20 Dec 2026): 20 API calls a day, one year of daily history. One
call returns a whole exchange's symbol list (with ISINs) and one call returns a listing's daily bars.
Symbols are matched by exchange, share-class ISIN and currency and the matches are kept in data/eodhd-symbols-v1.json, so a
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
import math
import re
from collections import defaultdict
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from exchange_identity import valid_isin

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
    """EODHD answered 402 or 429. Stop requests for this run."""


def _get(path: str, key: str, params: dict):
    url = API + path + "?" + urllib.parse.urlencode({**params, "api_token": key, "fmt": "json"})
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read(64 * 1024 * 1024 + 1)
    except urllib.error.HTTPError as e:
        if e.code in (402, 429):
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
        ex, ccy = EXCHANGES[mic]
        reg = registry.get(lid) or {}
        isin = r.get("isin") or reg.get("isin")
        if (not valid_isin(isin) or reg.get("isin", isin) != isin or reg.get("registryMic", mic) != mic
                or reg.get("currency", ccy) != ccy or r.get("currency", ccy) != ccy
                or (r.get("figi") and reg.get("figi", r["figi"]) != r["figi"])):
            continue
        out.append({"listingId": lid, "mic": mic, "isin": isin, "exchange": ex, "currency": ccy})
    return out


def _code_ok(code, exchange):
    return isinstance(code, str) and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,40}\." + exchange, code))


def _matches(listing, want, exchange):
    """Match both directions: reject ambiguous classes and reused provider codes."""
    by_isin, by_code = defaultdict(set), defaultdict(set)
    for row in listing if isinstance(listing, list) else []:
        if not isinstance(row, dict) or not isinstance(row.get("Code"), str):
            continue
        code = row["Code"] + "." + exchange
        if not _code_ok(code, exchange):
            continue
        pair = (row.get("Isin"), row.get("Currency"))
        if all(isinstance(value, str) for value in pair):
            by_isin[pair].add(code)
            by_code[code].add(pair)
        else:
            by_code[code].add(None)
    matched, ambiguous = {}, set()
    for t in want:
        if t["exchange"] != exchange:
            continue
        codes = by_isin[t["isin"], t["currency"]]
        if len(codes) == 1 and len(by_code[next(iter(codes))]) == 1:
            matched[t["listingId"]] = next(iter(codes))
        elif codes:
            ambiguous.add(t["listingId"])
    return matched, ambiguous


def match(listing: list, want: list[dict], exchange: str) -> dict[str, str]:
    return _matches(listing, want, exchange)[0]


def _day(value):
    try:
        day = date.fromisoformat(value)
        return day if day.isoformat() == value else None
    except (TypeError, ValueError):
        return None


def parse(bars: list, today: date) -> list[dict]:
    rows = {}
    for bar in bars if isinstance(bars, list) else []:
        if not isinstance(bar, dict) or any(isinstance(bar.get(k), bool) for k in ("open", "high", "low", "close")):
            continue
        day = _day(bar.get("date"))
        if day is None or not 0 <= (today - day).days <= RETAIN_DAYS:
            continue
        try:
            o, h, lo, c = (float(bar[k]) for k in ("open", "high", "low", "close"))
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if not (0 < lo <= c <= h and lo <= o <= h and math.isfinite(h)):
            continue
        volume = bar.get("volume")
        row = {"date": day.isoformat(), "open": o, "high": h, "low": lo, "close": c,
               "volume": volume if type(volume) in (int, float) and 0 <= volume < math.inf else None}
        if day in rows and row != rows[day]:
            return []  # never compare two bars for the same day
        rows[day] = row
    return [rows[day] for day in sorted(rows, reverse=True)]


def _same_listing(row, target):
    return all(row.get(k) == target[k] for k in ("listingId", "mic", "isin", "currency"))


def _saved(previous, targets_by_id, today):
    saved = {}
    for row in (previous or {}).get("rows", []):
        target = targets_by_id.get(row.get("listingId"))
        if (target and _same_listing(row, target) and _code_ok(row.get("symbol"), target["exchange"])
                and parse([row], today)):
            saved[target["listingId"]] = row
    return saved


def _cache_ok(entry, target, saved, today):
    """Old caches lack a MIC and currency. Require corroboration by the prior exact quote."""
    if not isinstance(entry, dict):
        return False
    matched = _day(entry.get("matched"))
    code = entry.get("code")
    if (not matched or matched > today or not _code_ok(code, target["exchange"])
            or entry.get("exchange", target["exchange"]) != target["exchange"]
            or entry.get("isin") != target["isin"] or (saved and saved["symbol"] != code)):
        return False
    if "mic" not in entry and "currency" not in entry:
        return bool(saved)
    return entry.get("mic") == target["mic"] and entry.get("currency") == target["currency"]


def run(want: list[dict], symbols: dict, previous: dict | None, key: str, today: date,
        get_list=fetch_list, get_bars=fetch_bars, pause: float = 1.0) -> tuple[list[dict], dict, dict]:
    """Rotate oldest first. Count attempts, including failed and rate-limited requests."""
    wanted = {t["listingId"]: t for t in want}
    old = _saved(previous, wanted, today)
    cache, exchanges = dict(symbols.get("symbols", {})), dict(symbols.get("exchanges", {}))
    for lid, target in wanted.items():
        if not _cache_ok(cache.get(lid), target, old.get(lid), today):
            cache.pop(lid, None)
    calls, failed, stopped, reasons = 0, [], False, {}
    for ex in sorted({t["exchange"] for t in want if t["listingId"] not in cache}):
        checked = _day(exchanges.get(ex))
        if stopped or calls >= CALL_BUDGET or (checked and 0 <= (today - checked).days < LIST_EVERY_DAYS):
            continue
        calls += 1
        try:
            listing = get_list(ex, key)
            if not isinstance(listing, list) or not any(
                    isinstance(r, dict) and isinstance(r.get("Code"), str)
                    and _code_ok(r["Code"] + "." + ex, ex) and valid_isin(r.get("Isin"))
                    and isinstance(r.get("Currency"), str) and re.fullmatch(r"[A-Z]{3}", r["Currency"])
                    for r in listing):
                raise ValueError("unusable symbol list")
        except (OverLimit, ValueError) as error:
            stopped = True
            for lid, t in wanted.items():
                if t["exchange"] == ex and lid not in cache:
                    reasons[lid] = "quota" if isinstance(error, OverLimit) else "list_failed"
            break
        exchanges[ex] = today.isoformat()
        matched, ambiguous = _matches(listing, want, ex)
        for lid, t in wanted.items():
            if t["exchange"] != ex:
                continue
            cache.pop(lid, None)
            if lid not in matched:
                reasons[lid] = "ambiguous" if lid in ambiguous else "no_symbol"
                continue
            cache[lid] = {"code": matched[lid], "isin": t["isin"], "mic": t["mic"],
                          "currency": t["currency"], "matched": today.isoformat()}
        time.sleep(pause)

    by = {}
    order = sorted(wanted, key=lambda lid: (old.get(lid, {}).get("date", ""), lid))
    for lid in order:
        if lid in reasons:
            continue
        if stopped or calls >= CALL_BUDGET:
            reasons[lid] = "deferred"
            continue
        if lid not in cache:
            reasons[lid] = "awaiting_list"
            continue
        t, code = wanted[lid], cache[lid]["code"]
        calls += 1
        try:
            got = parse(get_bars(code, key, today), today)
        except OverLimit:
            reasons[lid] = "quota"
            stopped = True
            continue
        except ValueError:
            got = []
        time.sleep(pause)
        if not got or (lid in old and got[0]["date"] < old[lid]["date"]):
            reasons[lid] = "older_close" if got else "no_bars"
            failed.append(lid)
            continue
        row = {"listingId": lid, "mic": t["mic"], "isin": t["isin"], "symbol": code,
               "currency": t["currency"], **got[0], "sourceUrl": "https://eodhd.com/financial-summary/" + code}
        if len(got) > 1:
            row["previous"] = {"date": got[1]["date"], "close": got[1]["close"]}
            row["changePct"] = round((got[0]["close"] / got[1]["close"] - 1) * 100, 2)
        by[lid] = row
    fresh = len(by)
    for lid, row in old.items():
        if lid not in by and row["symbol"] == cache.get(lid, {}).get("code"):
            by[lid] = row | {"priceStatus": "retained"}
    stats = {"targets": len(want), "matched": len(wanted.keys() & cache.keys()), "refreshed": fresh,
             "retained": len(by) - fresh, "calls": calls, "failed": failed, "stoppedEarly": stopped or "deferred" in reasons.values(),
             "skipped": reasons}
    return sorted(by.values(), key=lambda r: r["listingId"]), {"exchanges": exchanges, "symbols": cache}, stats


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
    # An empty collection is not evidence that the whole prior dataset should disappear.
    if args.write and want:
        SYMBOLS.write_text(json.dumps({"schemaVersion": 1, "source": "EODHD exchange symbol lists, matched by ISIN",
                                       **symbols}, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        if rows:
            OUT.write_text(json.dumps(document(rows, now), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
