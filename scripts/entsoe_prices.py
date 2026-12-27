"""ENTSO-E day-ahead prices (12.1.D) for European bidding zones, today and tomorrow.

Backup for energy.nordl.dev when Energy-Charts does not answer, and the source for zones nobody else covers there.
Published with attribution under the owner's data-use decision of 19 Dec 2026, as entsoe_power.py already does for
Finland and Denmark; 12.1.D is outside ENTSO-E's free re-use list.

A day-ahead price is set once, so a zone is asked only while a day is missing: today's, and tomorrow's once the
market has published it. Only complete market days (midnight to midnight, Brussels time; Cyprus by its own clock) are
kept. Nothing is interpolated or copied from another day. No token or raw response is ever written to the output.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta, timezone
from decimal import InvalidOperation
from zoneinfo import ZoneInfo
import argparse
import json
import os
import threading
import urllib.error
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

import entsoe_europe as europe
import entsoe_open as base
import entsoe_power as power

ROOT = Path(__file__).resolve().parents[1]
PATH = "data/entsoe-prices-v1.json"
MARKET = ZoneInfo("Europe/Brussels")
RUN_SECONDS = 150
WORKERS = 6
TOMORROW_FROM = time(13, 0)  # results are normally out by 12:57 Brussels time
# Italy is one control area for load, but seven price zones. The other price zones share the grid area's code.
ITALY = {"IT-North": "10Y1001A1001A73I", "IT-Centre-North": "10Y1001A1001A70O", "IT-Centre-South": "10Y1001A1001A71M",
         "IT-South": "10Y1001A1001A788", "IT-Calabria": "10Y1001C--00096J", "IT-Sicily": "10Y1001A1001A75E",
         "IT-Sardinia": "10Y1001A1001A74G"}
# BA has no day-ahead market. NO1, NO3-NO5, SE1 and SE2 have their own price source on energy.nordl.dev.
LEFT_OUT = {"IT", "BA", "NO1", "NO3", "NO4", "NO5", "SE1", "SE2"}
# Prices only: Kosovo trades on ALPEX together with Albania, Cyprus has had its own half-hourly market since October 2025.
PRICE_ONLY = {"XK": "10Y1001C--00100H", "CY": "10YCY-1001A0003J"}
ZONES = {**{z: eic for z, eic in europe.AREAS.items() if z not in LEFT_OUT}, **ITALY, **PRICE_ONLY}
OWN_CLOCK = {"CY": ZoneInfo("Asia/Nicosia")}  # every other market day runs from midnight to midnight in Brussels
RIGHTS = ("ENTSO-E 12.1.D is outside ENTSO-E's free re-use list. Published with attribution under the Nordl owner's "
          "data-use decision of 19 Dec 2026.")


def bounds(day, zone=None):
    """The zone's market day in UTC: 23 or 25 hours long when the clock changes."""
    return tuple(datetime.combine(d, time.min, OWN_CLOCK.get(zone, MARKET)).astimezone(timezone.utc) for d in (day, day + timedelta(days=1)))


def wanted(now):
    local = now.astimezone(MARKET)
    return [local.date()] + ([local.date() + timedelta(days=1)] if local.time() >= TOMORROW_FROM else [])


def full_day(points, day, zone=None):
    """The day's prices if every interval was reported at one resolution, else None."""
    start, end = bounds(day, zone)
    rows = [p for p in points if base.stamp(start) <= p[0] < base.stamp(end)]
    if not rows or len({p[1] for p in rows}) != 1:
        return None
    step = timedelta(minutes=rows[0][1])
    if [p[0] for p in rows] != [base.stamp(start + i * step) for i in range((end - start) // step)]:
        return None
    return {"startUtc": base.stamp(start), "resolutionMinutes": rows[0][1], "prices": [p[2] for p in rows]}


def _kept(previous, now):
    """Days from the previous file that are still today's or later."""
    today, out = now.astimezone(MARKET).date().isoformat(), {}
    for zone, z in ((previous or {}).get("zones") or {}).items():
        if zone in ZONES:
            out[zone] = {d: v for d, v in (z.get("days") or {}).items() if d >= today}
    return out


def collect(token, now=None, reader=base.read, clock=base.clock, previous=None, workers=WORKERS):
    now = now or datetime.now(timezone.utc)
    kept, want = _kept(previous, now), wanted(now)
    deadline, state, lock = clock() + RUN_SECONDS, {"blocked": False}, threading.Lock()

    def run(zone):
        days = dict(kept.get(zone, {}))
        missing = [d for d in want if d.isoformat() not in days]
        if not missing:
            return zone, {"status": "complete", "days": days}
        with lock:
            blocked = state["blocked"]
        if not token or blocked or clock() > deadline:
            return zone, {"status": "awaiting_token" if not token else "skipped_provider_limit" if blocked
                          else "skipped_time_budget", "days": days}
        eic = ZONES[zone]
        start, end = bounds(want[0], zone)[0], bounds(want[0] + timedelta(days=1), zone)[1]
        params = {"documentType": "A44", "in_Domain": eic, "out_Domain": eic, "contract_MarketAgreement.type": "A01"}
        try:
            points = power.parse_price(reader(params, token, start, end), params, start, end)["points"]
        except base.NoData:
            return zone, {"status": "no_data", "days": days}
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 429):
                with lock:
                    state["blocked"] = True
            return zone, {"status": "unavailable", "reason": "http_" + str(int(e.code)), "days": days}
        except ValueError as e:
            return zone, {"status": "unavailable", "reason": str(e)[:40], "days": days}  # our own short codes
        except (InvalidOperation, ET.ParseError, OSError) as e:
            return zone, {"status": "unavailable", "reason": type(e).__name__, "days": days}
        for d in missing:
            day = full_day(points, d, zone)
            if day:
                days[d.isoformat()] = {**day, "fetchedAt": base.stamp(now)}
        left = [d.isoformat() for d in want if d.isoformat() not in days]
        return zone, {"status": "incomplete" if left else "ok", **({"missing": left} if left else {}), "days": days}

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        zones = dict(pool.map(run, ZONES))
    return {"schemaVersion": 1, "generated": base.stamp(now), "source": base.SOURCE,
            "sourceUrl": "https://transparency.entsoe.eu/", "termsUrl": base.TERMS, "rights": RIGHTS,
            "attribution": "Source: ENTSO-E Transparency Platform", "unit": "EUR/MWh", "marketTimezone": "Europe/Brussels",
            "changes": "UTC. Complete market days only, at the finest resolution reported; prices[i] starts at startUtc + "
                       "i * resolutionMinutes. ENTSO-E's compressed curves are written out: a value holds to the next "
                       "point in its period.",
            "zones": {z: {"eic": ZONES[z], **({"marketTimezone": OWN_CLOCK[z].key} if z in OWN_CLOCK else {}), **zones[z]}
                      for z in ZONES}}


def due(previous, now):
    kept = _kept(previous, now)
    return any(d.isoformat() not in kept.get(z, {}) for z in ZONES for d in wanted(now))


def report(doc):
    print("ENTSO-E prices:", {z: v["status"] + (":" + v["reason"] if v.get("reason") else "") + " " + ",".join(
        f"{d}={len(x['prices'])}" for d, x in v["days"].items()) for z, v in doc["zones"].items()})


def build(root=ROOT, probe=None, now=None, reader=base.read):
    now = now or datetime.now(timezone.utc)
    path = root / PATH
    try:
        previous = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        previous = None
    if not probe and not due(previous, now):
        print("ENTSO-E prices: every published day is already here; no request made")
        return None
    doc = collect(os.getenv("STOCKWATCH_ENTSOE_TOKEN", "").strip(), now, reader, previous=None if probe else previous)
    report(doc)
    text = json.dumps(doc, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n"
    if probe:
        Path(probe).write_text(text, encoding="utf-8")
        return doc
    if not any(z["days"] for z in doc["zones"].values()):
        raise SystemExit("ENTSO-E prices: nothing collected; previous file kept")
    path.write_text(text, encoding="utf-8")
    catalog = root / "data/dataset-catalog.json"
    d = json.loads(catalog.read_text(encoding="utf-8"))
    d["datasets"] = [x for x in d["datasets"] if x.get("path") != PATH] + [
        {"name": "ENTSO-E day-ahead prices, European bidding zones", "path": PATH,
         "records": sum(len(x["prices"]) for z in doc["zones"].values() for x in z["days"].values()),
         "license": "Outside ENTSO-E's free re-use list; published with attribution under the owner's 19 Dec 2026 decision"}]
    catalog.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("  statuses:", dict(Counter(z["status"] for z in doc["zones"].values())))
    return doc


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", metavar="FILE", help="collect once and write only to FILE")
    build(probe=ap.parse_args().probe)
