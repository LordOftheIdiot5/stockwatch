"""End-of-day closes from the Zagreb Stock Exchange for tracked XZAG listings no other source prices.

The exchange's own website serves each security's daily trading history by ISIN as JSON, with no key
(owner data-rights decision, 19 Dec 2026: collected data usable with attribution). Plain requests with
Stockwatch's own user agent; no browser headers. One request per listing: the last two weeks of
daily rows. Only continuous-trading equity rows count (block trades are ignored); the close is the
exchange's last price for the day. Prices are in euro (Croatia adopted the euro on 1 Jan 2023).

Targets are chosen at run time: tracked XZAG listings with an ISIN and no price from another source.
If a request fails or regresses, retain only a valid matching observation for up to 30 days.

    python scripts/croatia_closes.py --write
"""
from __future__ import annotations

import argparse
import json
import re
import sys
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


def _date(raw, today, limit):
    if not isinstance(raw, str):
        return None
    try:
        day = date.fromisoformat(raw)
    except ValueError:
        return None
    if day.isoformat() == raw and today - timedelta(days=limit) <= day <= today:
        return day
    return None


def _number(raw):
    return type(raw) in (int, float) and 0 <= raw <= sys.float_info.max


def _valid_prices(o, h, lo, c, volume):
    return (all(_number(p) and p > 0 for p in (o, h, lo, c))
            and lo <= c <= h and lo <= o <= h and (volume is None or _number(volume)))


def _matches(raw, target):
    # The ZSE history route is scoped by ISIN. Never accept a contradictory
    # identifier if supplied on the response or on an individual observation.
    return all(raw.get(k, v) == v for k, v in (
        ("isin", target["isin"]), ("ISIN", target["isin"]), ("listingId", target["listingId"]),
        ("mic", target["mic"]), ("currency", "EUR"), ("currency_id", "EUR")))


def parse(doc: dict, today: date, target=None) -> list[dict]:
    rows = {}
    if (not isinstance(doc, dict) or doc.get("ErrMsg") or not isinstance(doc.get("rows"), list)
            or (target and not _matches(doc, target))):
        return []
    for b in doc["rows"]:
        if not isinstance(b, dict) or b.get("trading_model_id") != "CT" or b.get("security_class_id") != "EQTY":
            continue
        if target and not _matches(b, target):
            return []
        day = _date(b.get("date_yyyy_MM_dd"), today, 14)
        try:
            prices = [b[k] for k in ("open_price_n", "high_price_n", "low_price_n", "last_price_n")]
            if any(isinstance(p, bool) for p in prices):
                continue
            o, h, lo, c = map(float, prices)
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        vol = b.get("volume_n")
        if not day or not _valid_prices(o, h, lo, c, vol):
            continue
        row = {"date": day.isoformat(), "open": o, "high": h, "low": lo, "close": c, "volume": vol}
        if day in rows and rows[day] != row:
            return []  # no arbitrary winner on conflicting continuous-trading records
        rows[day] = row
    return [rows[day] for day in sorted(rows, reverse=True)]


def collect(want: list[dict], today: date, fetcher=fetch, pause: float = 1.0, *, reasons=None) -> tuple[list[dict], list[str]]:
    rows, failed = [], []
    for t in want:
        got = []
        try:
            doc = fetcher(t["isin"], today)
            got = parse(doc, today, t)
            reason = "source_error" if isinstance(doc, dict) and doc.get("ErrMsg") else "no_eligible_rows"
        except urllib.error.HTTPError:
            reason = "http_error"
        except (urllib.error.URLError, OSError):
            reason = "transport_error"
        except (ValueError, RecursionError):
            reason = "invalid_payload"
        time.sleep(pause)
        if not got:
            failed.append(t["listingId"])
            if reasons is not None:
                reasons[t["listingId"]] = reason
            continue
        row = {"listingId": t["listingId"], "mic": t["mic"], "isin": t["isin"], "currency": "EUR", **got[0],
               "sourceUrl": PAGE.format(isin=t["isin"])}
        if len(got) > 1:
            change = (got[0]["close"] / got[1]["close"] - 1) * 100
            if abs(change) < float("inf"):
                row["previous"] = {"date": got[1]["date"], "close": got[1]["close"]}
                row["changePct"] = round(change, 2)
        rows.append(row)
    return rows, failed


def _eligible(row, target, today, limit):
    if (not isinstance(row, dict) or row.get("priceStatus") not in (None, "retained")
            or not _matches(row, target) or row.get("mic") != "XZAG" or row.get("currency") != "EUR"
            or any(row.get(k) != target[k] for k in ("listingId", "mic", "isin"))
            or row.get("sourceUrl") != PAGE.format(isin=target["isin"])
            or not _date(row.get("date"), today, limit)
            or not _valid_prices(*(row.get(k) for k in ("open", "high", "low", "close", "volume")))):
        return None
    clean = {k: row.get(k) for k in ("listingId", "mic", "isin", "currency", "date", "open", "high", "low",
                                     "close", "volume", "sourceUrl")}
    prior = row.get("previous")
    if (isinstance(prior, dict) and _date(prior.get("date"), today, RETAIN_DAYS)
            and _matches(prior, target) and prior["date"] < row["date"] and _number(prior.get("close")) and prior["close"] > 0):
        change = (row["close"] / prior["close"] - 1) * 100
        if abs(change) < float("inf"):
            clean.update(previous={"date": prior["date"], "close": prior["close"]}, changePct=round(change, 2))
    return clean


def merge(new: list[dict], previous: dict | None, failed: list[str], today: date, *, want, reasons=None) -> list[dict]:
    """Compare dated observations only after binding both batches to today's targets."""
    old = previous.get("rows") if isinstance(previous, dict) else None
    old = old if isinstance(old, list) else []

    def single(batch, target, days):
        matches = [r for r in batch if isinstance(r, dict) and r.get("listingId") == target["listingId"]]
        if len(matches) != 1 or (batch is new and matches[0].get("priceStatus") == "retained"):
            return None
        return _eligible(matches[0], target, today, days)

    rows = []
    for target in sorted(want, key=lambda t: t["listingId"]):
        lid = target["listingId"]
        if (target.get("mic") != "XZAG" or not isinstance(target.get("isin"), str)
                or not re.fullmatch(r"HR[A-Z0-9]{9}[0-9]", target["isin"])
                or sum(r["listingId"] == lid or r.get("isin") == target["isin"] for r in want) != 1):
            continue
        fresh = single(new, target, 14) if lid not in failed else None
        retained = single(old, target, RETAIN_DAYS)
        if retained and (not fresh or fresh["date"] < retained["date"]):
            rows.append(retained | {"priceStatus": "retained"})
            if fresh and reasons is not None:
                reasons[lid] = "older_batch"
        elif fresh:
            rows.append(fresh)
    return rows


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
    reasons = {}
    rows, failed = collect(want, now.date(), reasons=reasons)
    previous = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else None
    merged = merge(rows, previous, failed, now.date(), want=want, reasons=reasons)
    doc = document(merged, now)
    print("CROATIA_CLOSES " + json.dumps({"targets": len(want), "priced": len(merged) - doc["coverage"]["retained"],
                                     "retained": doc["coverage"]["retained"], "failed": failed, "reasons": reasons}), flush=True)
    if args.write and (doc["rows"] or previous):
        OUT.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
