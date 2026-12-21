"""ENTSO-E power backup for Nordl One: actual load (6.1.A), actual generation per type (16.1.B&C)
and day-ahead prices (12.1.D) for Finland and Denmark (DK1, DK2).

Nordl One reads Fingrid (Finland) and Energinet (Denmark) first and falls back to this file when
either is unavailable or late. These three ENTSO-E datasets are outside its free re-use list; they
are published with attribution under the owner's data-use decision of 19 Dec 2026, and every file
says so. Kept apart from data/entsoe-open.json, whose free-re-use-only scope and tests are unchanged.

Reuses the bounded request, XML and period guards of entsoe_open. Values are reported points only:
nothing is interpolated, A03 curves are not expanded, gaps stay gaps. No token or raw response is
ever written to the output.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import argparse
import json
import os
import urllib.error
import xml.etree.ElementTree as ET
from pathlib import Path

import entsoe_open as base

ROOT = Path(__file__).resolve().parents[1]
PATH = "data/entsoe-power-v1.json"
ZONES = {z: base.ZONES[z] for z in ("FI", "DK1", "DK2")}
PSR = {"B01": "Biomass", "B02": "Lignite", "B03": "Coal-derived gas", "B04": "Gas", "B05": "Hard coal",
       "B06": "Oil", "B07": "Oil shale", "B08": "Peat", "B09": "Geothermal", "B10": "Hydro pumped storage",
       "B11": "Hydro run-of-river", "B12": "Hydro reservoir", "B13": "Marine", "B14": "Nuclear",
       "B15": "Other renewable", "B16": "Solar", "B17": "Waste", "B18": "Wind offshore", "B19": "Wind onshore",
       "B20": "Other", "B25": "Energy storage"}
RIGHTS = ("ENTSO-E 6.1.A, 12.1.D and 16.1.B&C are outside ENTSO-E's free re-use list. Published with attribution "
          "under the Nordl owner's data-use decision of 19 Dec 2026, as a backup for Fingrid and Energinet.")
MAX_POINTS = 96 * 2 + 8  # two days at 15 minutes, with room for a clock change


def _points(ts, value_tag, start, end, low, high):
    """[[startUtc, minutes, value], ...] for one TimeSeries.

    A01: one point per interval, gaps stay gaps. A03 (variable-sized blocks, ENTSO-E's
    compressed form): a point's value holds for every interval up to the next point in
    its Period, and the last point holds to the Period's end.
    """
    blocks = (ts.findtext("curveType") or "A01") == "A03"
    out = {}
    for a, minutes, count, p in base.periods(ts):
        values = {}
        for point in p.findall("Point"):
            i = int(point.findtext("position") or "")
            if i < 1 or i > count or i in values:
                raise ValueError("position")
            value = Decimal(point.findtext(value_tag) or "")
            if not value.is_finite() or value < low or value > high:
                raise ValueError("value")
            values[i] = float(value)
        positions = sorted(values)
        if blocks and positions and positions[0] != 1:
            raise ValueError("a03_start")
        for n, i in enumerate(positions):
            stop = (positions[n + 1] if n + 1 < len(positions) else count + 1) if blocks else i + 1
            for j in range(i, stop):
                t = a + (j - 1) * timedelta(minutes=minutes)
                if start <= t < end:
                    key = base.stamp(t)
                    if key in out and out[key][2] != values[i]:
                        raise ValueError("overlap")
                    out[key] = [key, minutes, values[i]]
    return out


def _curve_ok(ts):
    if (ts.findtext("curveType") or "A01") not in ("A01", "A03") or ts.find("cancelledTS") is not None:
        raise ValueError("unsupported_curve")


def parse_load(raw, params, start, end):
    eic = params["outBiddingZone_Domain"]
    rows = {}
    for root in base.roots(raw, "GL_MarketDocument", "A65"):
        if root.findtext("process.processType") != "A16":
            raise ValueError("not_actual")
        series = root.findall("TimeSeries")
        if not series or len(series) > 30:
            raise ValueError("series")
        for ts in series:
            if ts.findtext("outBiddingZone_Domain.mRID") != eic:
                raise ValueError("wrong_area")
            if ts.findtext("quantity_Measure_Unit.name") != "MAW":
                raise ValueError("not_mw")
            _curve_ok(ts)
            for k, v in _points(ts, "quantity", start, end, Decimal(0), Decimal(100000)).items():
                if k in rows and rows[k][2] != v[2]:
                    raise ValueError("overlap")
                rows[k] = v
    if not rows or len(rows) > MAX_POINTS:
        raise ValueError("no_or_excess_points")
    return {"points": [rows[k] for k in sorted(rows)]}


def parse_generation(raw, params, start, end):
    eic = params["in_Domain"]
    types = {}
    for root in base.roots(raw, "GL_MarketDocument", "A75"):
        if root.findtext("process.processType") != "A16":
            raise ValueError("not_actual")
        series = root.findall("TimeSeries")
        if not series or len(series) > 60:
            raise ValueError("series")
        for ts in series:
            # Consumption series (e.g. pumped-storage pumping) name the zone as out-domain: not production.
            if ts.findtext("outBiddingZone_Domain.mRID") and not ts.findtext("inBiddingZone_Domain.mRID"):
                continue
            if ts.findtext("inBiddingZone_Domain.mRID") != eic:
                raise ValueError("wrong_area")
            if ts.findtext("quantity_Measure_Unit.name") != "MAW":
                raise ValueError("not_mw")
            code = ts.findtext("MktPSRType/psrType") or ""
            if code not in PSR:
                raise ValueError("psr_type")
            _curve_ok(ts)
            rows = types.setdefault(code, {})
            for k, v in _points(ts, "quantity", start, end, Decimal(0), Decimal(100000)).items():
                if k in rows and rows[k][2] != v[2]:
                    raise ValueError("overlap")
                rows[k] = v
    types = {c: r for c, r in types.items() if r}
    if not types or any(len(r) > MAX_POINTS for r in types.values()):
        raise ValueError("no_or_excess_points")
    return {"types": {c: {"name": PSR[c], "points": [r[k] for k in sorted(r)]} for c, r in sorted(types.items())}}


def parse_price(raw, params, start, end):
    eic = params["in_Domain"]
    by_res = {}
    for root in base.roots(raw, "Publication_MarketDocument", "A44"):
        series = root.findall("TimeSeries")
        if not series or len(series) > 30:
            raise ValueError("series")
        for ts in series:
            if ts.findtext("in_Domain.mRID") != eic or ts.findtext("out_Domain.mRID") != eic:
                raise ValueError("wrong_area")
            if ts.findtext("currency_Unit.name") != "EUR" or ts.findtext("price_Measure_Unit.name") != "MWH":
                raise ValueError("not_eur_mwh")
            _curve_ok(ts)
            # Some zones publish a second classification sequence for the same hours; keep the main one (1).
            seq = ts.findtext("classificationSequence_AttributeInstanceComponent.position") or "1"
            if seq != "1":
                continue
            pts = _points(ts, "price.amount", start, end, Decimal(-10000), Decimal(100000))
            for k, v in pts.items():
                rows = by_res.setdefault(v[1], {})
                if k in rows and rows[k][2] != v[2]:
                    raise ValueError("overlap")
                rows[k] = v
    if not by_res:
        raise ValueError("no_points")
    # Since the 15-minute day-ahead market some answers carry both an hourly and a 15-minute series:
    # keep the finest one rather than mixing them.
    rows = by_res[min(by_res)]
    if len(rows) > MAX_POINTS:
        raise ValueError("excess_points")
    return {"points": [rows[k] for k in sorted(rows)]}


def plan(now):
    hour = now.replace(minute=0, second=0, microsecond=0)
    # Two days back: Denmark's actuals reach ENTSO-E hours late, so a 24-hour window often holds only a few.
    recent = (hour - timedelta(days=2), hour)
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    prices = (day, day + timedelta(days=2))  # today and, after about 12:45 CET, tomorrow
    for zone, eic in ZONES.items():
        yield zone, "load", {"documentType": "A65", "processType": "A16", "outBiddingZone_Domain": eic}, parse_load, recent
        yield zone, "generation", {"documentType": "A75", "processType": "A16", "in_Domain": eic}, parse_generation, recent
        yield zone, "price", {"documentType": "A44", "in_Domain": eic, "out_Domain": eic,
                              "contract_MarketAgreement.type": "A01"}, parse_price, prices


def _read_retry(reader, params, token, start, end):
    """One retry after an ENTSO-E server error (5xx, incl. its 599) or a timeout; never after 4xx."""
    try:
        return reader(params, token, start, end)
    except urllib.error.HTTPError as e:
        if e.code < 500:
            raise
    except (TimeoutError, urllib.error.URLError):
        pass
    return reader(params, token, start, end)


def collect(token, now=None, reader=base.read):
    now = now or datetime.now(timezone.utc)
    zones, blocked, ok = {}, False, 0
    deadline = base.clock() + base.RUN_SECONDS
    for zone, kind, params, parser, (start, end) in plan(now):
        row = {"startUtc": base.stamp(start), "endUtc": base.stamp(end),
               "unit": "EUR/MWh" if kind == "price" else "MW"}
        if not token:
            row["status"] = "awaiting_token"
        elif blocked:
            row["status"] = "skipped_provider_limit"
        elif base.clock() > deadline:
            row["status"] = "skipped_time_budget"
        else:
            try:
                row.update(parser(_read_retry(reader, params, token, start, end), params, start, end))
                row["status"] = "ok"
                ok += 1
            except base.NoData:
                row["status"] = "no_data"
            except urllib.error.HTTPError as e:
                row.update(status="unavailable", httpStatus=int(e.code))
                if e.code in (401, 403, 429):
                    blocked = True
            except ValueError as e:
                # Our own short check codes (e.g. "overlap"), never a URL or response text.
                row.update(status="unavailable", reason=str(e)[:40])
            except (InvalidOperation, ET.ParseError, OSError) as e:
                row.update(status="unavailable", reason=type(e).__name__)
            except Exception:
                row["status"] = "unavailable"
        zones.setdefault(zone, {})[kind] = row
    return {"schemaVersion": 1, "generated": base.stamp(now), "source": base.SOURCE,
            "sourceUrl": "https://transparency.entsoe.eu/", "license": "CC BY 4.0", "licenseUrl": base.LICENSE,
            "termsUrl": base.TERMS, "rights": RIGHTS,
            "purpose": "Backup for Nordl One when Fingrid (Finland) or Energinet (Denmark) are unavailable or late.",
            "knownGaps": "Denmark generation by type: ENTSO-E returned no data for DK1/DK2 even over 7 days (checked 21 Dec 2026); kept in the plan so it fills in if ENTSO-E resumes.",
            "changes": "UTC, MW and EUR/MWh; points are [startUtc, resolution minutes, value]. A01 curves: reported "
                       "points only, gaps stay gaps. A03 curves expanded per ENTSO-E: a value holds to the next point in its period. Load and generation: the last 48 hours to the start of the "
                       "current hour. Prices: today and tomorrow when published; finest resolution kept.",
            "okSeries": ok, "zones": zones}


def build(root=ROOT, probe=False):
    doc = collect(os.getenv("STOCKWATCH_ENTSOE_TOKEN", "").strip())
    summary = {z: {k: (v["status"], len(v.get("points", [])) or len(v.get("types", {}))) for k, v in kinds.items()}
               for z, kinds in doc["zones"].items()}
    print("ENTSO-E power:", doc["okSeries"], "of 9 series ok", json.dumps(summary))
    for z, kinds in doc["zones"].items():
        for k, v in kinds.items():
            if v.get("reason") or v.get("httpStatus"):
                print("  ", z, k, v["status"], v.get("reason") or v.get("httpStatus"))
    if probe:
        return doc
    if doc["okSeries"] == 0:
        # Never replace a good file with an empty one; the watchdog reports the gap.
        raise SystemExit("ENTSO-E power: no series collected; previous file kept")
    path = root / PATH
    path.write_text(json.dumps(doc, separators=(",", ":"), allow_nan=False) + "\n", encoding="utf-8")
    catalog = root / "data/dataset-catalog.json"
    d = json.loads(catalog.read_text(encoding="utf-8"))
    count = sum(len(v.get("points", [])) + sum(len(t["points"]) for t in v.get("types", {}).values())
                for kinds in doc["zones"].values() for v in kinds.values())
    d["datasets"] = [x for x in d["datasets"] if x.get("path") != PATH] + [
        {"name": "ENTSO-E power backup (Finland, Denmark)", "path": PATH, "records": count,
         "license": "CC BY 4.0 attribution; outside ENTSO-E's free re-use list, published under the owner's 19 Dec 2026 decision"}]
    catalog.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return doc


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", action="store_true", help="collect and print a summary; write nothing")
    build(probe=ap.parse_args().probe)
