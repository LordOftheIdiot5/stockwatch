"""ENTSO-E Europe grid: actual load (6.1.A), actual generation per type (16.1.B&C) for every bidding zone and
control area Nordl shows, and physical cross-border flows (12.1.G) for the borders between them.

Backup and second source for the Europe grid layer on energy.nordl.dev (Energy-Charts, CC BY 4.0) and for Nordl
One's Europe grid widgets. Published with attribution under the owner's data-use decision of 19 Dec 2026, as
entsoe_power.py is; kept in its own file so that file's FI/DK1/DK2 backup contract is unchanged.

Reuses the bounded request, XML and period guards of entsoe_open and the load/generation parsers of entsoe_power.
Hourly values are means of complete hours only: an hour missing any reported interval stays out, nothing is
interpolated. A value that ENTSO-E leaves out because it equals the one before it (curve type A03) is a reported value
and counts, inside the period it was sent in; a gap between two periods stays a gap. Flow directions are kept apart;
the net is given only for hours where both directions were reported. No token or raw response is ever written to the output.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import argparse
import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
import urllib.error
import xml.etree.ElementTree as ET
from pathlib import Path

import entsoe_open as base
import entsoe_power as power

ROOT = Path(__file__).resolve().parents[1]
PATH = "data/entsoe-europe-v1.json"
RUN_SECONDS = 540  # the 3-hourly job has a 20-minute limit and runs entsoe_power.py first
WORKERS = 6        # parallel requests; far below ENTSO-E's 400 a minute
KEEP_HOURS = 24    # a series not refreshed keeps its last good row this long

# EIC codes as ENTSO-E publishes them (cross-checked with entsoe-py's Area table). Italy is read as one control
# area (IT); Ireland and Northern Ireland as the single electricity market (IE-SEM).
AREAS = {
    "AL": "10YAL-KESH-----5", "AT": "10YAT-APG------L", "BA": "10YBA-JPCC-----D", "BE": "10YBE----------2",
    "BG": "10YCA-BULGARIA-R", "CH": "10YCH-SWISSGRIDZ", "CZ": "10YCZ-CEPS-----N", "DE-LU": "10Y1001A1001A82H",
    "DK1": "10YDK-1--------W", "DK2": "10YDK-2--------M", "EE": "10Y1001A1001A39I", "ES": "10YES-REE------0",
    "FI": "10YFI-1--------U", "FR": "10YFR-RTE------C", "GR": "10YGR-HTSO-----Y", "HR": "10YHR-HEP------M",
    "HU": "10YHU-MAVIR----U", "IE-SEM": "10Y1001A1001A59C", "IT": "10YIT-GRTN-----B", "LT": "10YLT-1001A0008Q",
    "LV": "10YLV-1001A00074", "ME": "10YCS-CG-TSO---S", "MK": "10YMK-MEPSO----8", "NL": "10YNL----------L",
    "NO1": "10YNO-1--------2", "NO2": "10YNO-2--------T", "NO3": "10YNO-3--------J", "NO4": "10YNO-4--------9",
    "NO5": "10Y1001A1001A48H", "PL": "10YPL-AREA-----S", "PT": "10YPT-REN------W", "RO": "10YRO-TEL------P",
    "RS": "10YCS-SERBIATSOV", "SE1": "10Y1001A1001A44P", "SE2": "10Y1001A1001A45N", "SE3": "10Y1001A1001A46L",
    "SE4": "10Y1001A1001A47J", "SI": "10YSI-ELES-----O", "SK": "10YSK-SEPS-----K",
}

# Areas of which only the borders are read (MORE_BORDERS), not demand or generation.
BORDER_AREAS = {
    "MD": "10Y1001A1001A990", "MT": "10Y1001A1001A93C", "TR": "10YTR-TEIAS----W", "UA": "10Y1001C--00003F",
    "XK": "10Y1001C--00100H",
}
EIC = {**AREAS, **BORDER_AREAS}

# Borders between different countries (entsoe-py's neighbour table, limited to AREAS). Internal splits such as
# NO1-NO2 or DK1-DK2 are left to Statnett and Energinet.
BORDERS = (
    ("DE-LU", "AT"), ("DE-LU", "BE"), ("DE-LU", "CH"), ("DE-LU", "CZ"), ("DE-LU", "DK1"), ("DE-LU", "DK2"),
    ("DE-LU", "FR"), ("DE-LU", "NL"), ("DE-LU", "NO2"), ("DE-LU", "PL"), ("DE-LU", "SE4"),
    ("FR", "BE"), ("FR", "CH"), ("FR", "ES"), ("FR", "IT"), ("NL", "BE"), ("NL", "NO2"), ("NL", "DK1"),
    ("CH", "AT"), ("CH", "IT"), ("AT", "CZ"), ("AT", "HU"), ("AT", "IT"), ("AT", "SI"), ("CZ", "PL"), ("CZ", "SK"),
    ("NO2", "DK1"), ("HU", "HR"), ("HU", "RO"), ("HU", "RS"), ("HU", "SI"), ("HU", "SK"), ("IT", "GR"),
    ("IT", "ME"), ("IT", "SI"), ("ES", "PT"), ("SI", "HR"), ("RS", "AL"), ("RS", "BA"), ("RS", "BG"), ("RS", "HR"),
    ("RS", "ME"), ("RS", "MK"), ("RS", "RO"), ("PL", "LT"), ("PL", "SE4"), ("PL", "SK"), ("ME", "AL"), ("ME", "BA"),
    ("DK1", "SE3"), ("RO", "BG"), ("LT", "LV"), ("LT", "SE4"), ("BG", "GR"), ("BG", "MK"), ("SE3", "FI"),
    ("SE3", "NO1"), ("LV", "EE"), ("BA", "HR"), ("EE", "FI"), ("DK2", "SE4"), ("FI", "NO4"), ("FI", "SE1"),
    ("NO4", "SE1"), ("NO4", "SE2"), ("NO3", "SE2"), ("MK", "GR"), ("GR", "AL"),
)
# Borders with BORDER_AREAS. A list of their own: entsoe_outages.py asks for the lines on BORDERS.
MORE_BORDERS = (
    ("PL", "UA"), ("SK", "UA"), ("HU", "UA"), ("RO", "UA"), ("MD", "UA"), ("RO", "MD"), ("BG", "TR"), ("GR", "TR"),
    ("RS", "XK"), ("ME", "XK"), ("MK", "XK"), ("AL", "XK"), ("IT", "MT"),
)
RIGHTS = ("ENTSO-E 6.1.A, 16.1.B&C and 12.1.G are published here with attribution under the Nordl owner's data-use "
          "decision of 19 Dec 2026 (6.1.A and 16.1.B&C are outside ENTSO-E's free re-use list).")


def hourly(points):
    """[[hourUtc, mean]] for hours whose every interval was reported. points: [[startUtc, minutes, value]]."""
    hours = {}
    for start, minutes, value in points:
        t = datetime.fromisoformat(start.replace("Z", "+00:00"))
        if 60 % minutes:
            continue
        hours.setdefault(t.replace(minute=0), {})[t.minute] = (minutes, value)
    out = []
    for h in sorted(hours):
        got = hours[h]
        minutes = {m for m, _ in got.values()}
        if len(minutes) != 1:
            continue
        step = minutes.pop()
        if sorted(got) != list(range(0, 60, step)):
            continue
        out.append([base.stamp(h), round(sum(v for _, v in got.values()) / len(got), 1)])
    return out


def parse_flow(raw, params, start, end):
    """Physical flow in one direction. Repeated values are read as for load and prices (entsoe_power._points).
    Not entsoe_open.parse: that keeps only the points ENTSO-E wrote out, so a steady flow lost its hours."""
    rows = {}
    for root in base.roots(raw, "Publication_MarketDocument", params["documentType"]):
        series = root.findall("TimeSeries")
        if not series or len(series) > 30:
            raise ValueError("series")
        for ts in series:
            if any(ts.findtext(k + ".mRID") != params[k.replace(".", "_")] for k in ("in_Domain", "out_Domain")):
                raise ValueError("wrong_direction")
            if ts.findtext("quantity_Measure_Unit.name") != "MAW":
                raise ValueError("not_mw")
            power._curve_ok(ts)
            for k, v in power._points(ts, "quantity", start, end, Decimal(0), Decimal(100000)).items():
                if k in rows and rows[k][2] != v[2]:
                    raise ValueError("overlap")
                rows[k] = v
    if not rows or len(rows) > power.MAX_POINTS:
        raise ValueError("no_or_excess_points")
    return {"points": [rows[k] for k in sorted(rows)]}


def plan(now):
    hour = now.replace(minute=0, second=0, microsecond=0)
    window = (hour - timedelta(days=1), hour)
    for area, eic in AREAS.items():
        yield ("area", area, "load"), {"documentType": "A65", "processType": "A16", "outBiddingZone_Domain": eic}, \
            power.parse_load, window
        yield ("area", area, "generation"), {"documentType": "A75", "processType": "A16", "in_Domain": eic}, \
            power.parse_generation, window
    for a, b in BORDERS + MORE_BORDERS:
        for src, dst in ((a, b), (b, a)):
            yield ("flow", a + ">" + b, src + ">" + dst), {"documentType": "A11", "out_Domain": EIC[src],
                                                          "in_Domain": EIC[dst]}, parse_flow, window


def project(kind, parsed):
    if kind == "generation":
        types = {}
        for code, t in parsed["types"].items():
            rows = hourly(t["points"])
            if rows:
                types[code] = {"name": t["name"], "hourly": rows}
        return {"types": types}
    return {"hourly": hourly(parsed["points"])}


def _previous_rows(previous, now):
    """Last good rows of the previous file, by plan key, if fetched within KEEP_HOURS."""
    out = {}
    if not isinstance(previous, dict):
        return out

    def fresh(row):
        try:
            t = datetime.fromisoformat(str(row.get("fetchedAt")).replace("Z", "+00:00"))
        except ValueError:
            return False
        return row.get("status") == "ok" and timedelta(0) <= now - t <= timedelta(hours=KEEP_HOURS)
    for area, a in (previous.get("areas") or {}).items():
        for kind in ("load", "generation"):
            row = (a or {}).get(kind) or {}
            if area in AREAS and fresh(row):
                out[("area", area, kind)] = row
    for key, f in (previous.get("flows") or {}).items():
        a, b = (key.split(">") + [""])[:2]
        for side, kind in (("aToB", a + ">" + b), ("bToA", b + ">" + a)):
            row = (f or {}).get(side) or {}
            if fresh(row):
                out[("flow", key, kind)] = row
    return out


def collect(token, now=None, reader=base.read, clock=base.clock, previous=None, workers=WORKERS):
    """One pass over the plan, WORKERS requests at a time (ENTSO-E allows 400 a minute; single answers can take
    30 s). Series fetched longest ago go first, so successive runs cover every area and border even when one run's
    time budget ends early; a series not refreshed keeps its last good row (with its own fetchedAt) for KEEP_HOURS."""
    now = now or datetime.now(timezone.utc)
    jobs = list(plan(now))
    carried = _previous_rows(previous, now)
    order = sorted(range(len(jobs)), key=lambda i: (carried.get(jobs[i][0], {}).get("fetchedAt") or "", i))
    deadline = clock() + RUN_SECONDS
    state, lock = {"blocked": False}, threading.Lock()

    def run(i):
        (section, key, kind), params, parser, (start, end) = jobs[i]
        row = {}
        with lock:
            blocked, late = state["blocked"], bool(token) and clock() > deadline
        if not token:
            row["status"] = "awaiting_token"
        elif blocked:
            row["status"] = "skipped_provider_limit"
        elif late:
            row["status"] = "skipped_time_budget"
        else:
            try:
                row.update(project(kind, parser(power._read_retry(reader, params, token, start, end), params, start, end)))
                row.update(status="ok", fetchedAt=base.stamp(now))
            except base.NoData:
                row["status"] = "no_data"
            except urllib.error.HTTPError as e:
                row.update(status="unavailable", httpStatus=int(e.code))
                if e.code in (401, 403, 429):
                    with lock:
                        state["blocked"] = True
            except ValueError as e:
                row.update(status="unavailable", reason=str(e)[:40])
            except (InvalidOperation, ET.ParseError, OSError) as e:
                row.update(status="unavailable", reason=type(e).__name__)
            except Exception:
                row["status"] = "unavailable"
        return i, row

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        results = dict(pool.map(run, order))
    areas, flows, ok, kept = {}, {}, 0, 0
    for i, ((section, key, kind), _, _, _) in enumerate(jobs):
        row = results[i]
        if row["status"] == "ok":
            ok += 1
        elif (section, key, kind) in carried:
            row = {**carried[(section, key, kind)], "carried": True, "lastAttempt": row["status"]}
            kept += 1
        if section == "area":
            areas.setdefault(key, {"eic": AREAS[key]})[kind] = row
        else:
            a, b = key.split(">")
            border = flows.setdefault(key, {"from": a, "to": b})
            border["aToB" if kind == key else "bToA"] = row
    for border in flows.values():
        x, y = border.get("aToB", {}), border.get("bToA", {})
        if x.get("status") == "ok" and y.get("status") == "ok":
            back = dict(y["hourly"])
            border["netAToB"] = [[t, round(v - back[t], 1)] for t, v in x["hourly"] if t in back]
    return {"schemaVersion": 1, "generated": base.stamp(now), "source": base.SOURCE,
            "sourceUrl": "https://transparency.entsoe.eu/", "license": "CC BY 4.0", "licenseUrl": base.LICENSE,
            "termsUrl": base.TERMS, "rights": RIGHTS,
            "attribution": "Source: ENTSO-E Transparency Platform",
            "purpose": "Second source and backup for the Europe grid layer (Energy-Charts) on energy.nordl.dev and "
                       "Nordl One.",
            "window": {"startUtc": base.stamp(now.replace(minute=0, second=0, microsecond=0) - timedelta(days=1)),
                       "endUtc": base.stamp(now.replace(minute=0, second=0, microsecond=0))},
            "units": "MW",
            "changes": "UTC hour-start means of complete hours only (every reported interval present); gaps stay "
                       "gaps. A value that holds until the next one (curve type A03) counts for every interval it "
                       "holds, inside its own period. Generation by ENTSO-E production type (psr code). Flows: aToB "
                       "and bToA are physical "
                       "flows as reported (12.1.G, MW, non-negative); netAToB = aToB - bToA where both were reported.",
            "okSeries": ok, "carriedSeries": kept, "areas": areas, "flows": flows}


def build(root=ROOT, probe=False):
    try:
        previous = json.loads((root / PATH).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        previous = None
    doc = collect(os.getenv("STOCKWATCH_ENTSOE_TOKEN", "").strip(), previous=previous)
    statuses = {}
    for a in doc["areas"].values():
        for k in ("load", "generation"):
            statuses[a[k]["status"]] = statuses.get(a[k]["status"], 0) + 1
    for f in doc["flows"].values():
        for k in ("aToB", "bToA"):
            statuses[f[k]["status"]] = statuses.get(f[k]["status"], 0) + 1
    print("ENTSO-E Europe:", doc["okSeries"], "series ok,", doc["carriedSeries"], "kept from earlier runs",
          json.dumps(statuses, sort_keys=True))
    for name, a in doc["areas"].items():
        for k in ("load", "generation"):
            if a[k].get("reason") or a[k].get("httpStatus"):
                print("  ", name, k, a[k]["status"], a[k].get("reason") or a[k].get("httpStatus"))
    if probe:
        return doc
    if doc["okSeries"] == 0:
        raise SystemExit("ENTSO-E Europe: no series collected; previous file kept")
    path = root / PATH
    path.write_text(json.dumps(doc, separators=(",", ":"), allow_nan=False) + "\n", encoding="utf-8")
    catalog = root / "data/dataset-catalog.json"
    d = json.loads(catalog.read_text(encoding="utf-8"))
    count = sum(len(a[k].get("hourly", [])) for a in doc["areas"].values() for k in ("load",)) + sum(
        len(t["hourly"]) for a in doc["areas"].values() for t in a["generation"].get("types", {}).values()) + sum(
        len(f[k].get("hourly", [])) for f in doc["flows"].values() for k in ("aToB", "bToA"))
    d["datasets"] = [x for x in d["datasets"] if x.get("path") != PATH] + [
        {"name": "ENTSO-E Europe grid (load, generation by type, cross-border physical flows)", "path": PATH,
         "records": count,
         "license": "CC BY 4.0 attribution; 6.1.A and 16.1.B&C outside ENTSO-E's free re-use list, published under "
                    "the owner's 19 Dec 2026 decision"}]
    catalog.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return doc


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", action="store_true", help="collect and print a summary; write nothing")
    build(probe=ap.parse_args().probe)
