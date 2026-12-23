"""ENTSO-E outages in Europe: power plant units and main power lines that are out now or within two days.

Two datasets with different rights, kept apart in the file so either can be dropped:
  lines   10.1.A&B unavailability in the transmission grid (A78). On ENTSO-E's free re-use list (items 6 and 7,
          list of 18 Oct 2023), CC BY 4.0.
  plants  15.1.A&B unavailability of generation units of 100 MW or more (A80). NOT on the free re-use list:
          ENTSO-E's terms (3.1) ask re-users to seek the data owner's agreement. Set PLANTS = False to leave it out.

Offshore grid outages (10.1.C) are not on the list either and are not collected. Borders with Great Britain, Moldova
and Turkey are not requested (list exceptions).

energy.nordl.dev reads the published file and matches units to its own plant files. Reuses the bounded request and
XML guards of entsoe_open; runs inside the existing hourly entsoe-power.yml job. Each query is repeated at most
every REFRESH_HOURS; one that failed or did not fit in the time budget is tried again by the next run. The newest
version of each message wins; withdrawn and cancelled messages are removed. No token or raw response is written.
"""
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import argparse
import io
import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
import urllib.error
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import entsoe_open as base
import entsoe_europe as europe
import entsoe_power as power

ROOT = Path(__file__).resolve().parents[1]
PATH = "data/entsoe-outages-v1.json"
PLANTS = True
RUN_SECONDS = 300
WORKERS = 6           # parallel requests; far below ENTSO-E's 400 a minute
REFRESH_HOURS = 3
KEEP_HOURS = 12       # a query not refreshed keeps its last good rows this long
AHEAD = timedelta(days=2)
PAGE = 200            # ENTSO-E returns at most 200 messages an answer
MAX_PAGES = 5
MAX_UNZIPPED = 60_000_000
LARGE_MW = 100        # smallest reduction kept for a plant unit
LONGEST = timedelta(days=30 * 366)
RESOLUTIONS = {**base.OUTAGE_RES, "P1D": 1440}
KIND = {"A53": "planned", "A54": "fault"}
SOURCES = {
    "entsoe-lines": {"name": "ENTSO-E Transparency Platform: unavailability in the transmission grid (10.1.A&B)",
                     "licence": "CC BY 4.0", "openLicence": True},
    "entsoe-plants": {"name": "ENTSO-E Transparency Platform: unavailability of generation units (15.1.A&B)",
                      "licence": "Not on ENTSO-E's free re-use list; attribution under the owner's 19 Dec 2026 decision",
                      "openLicence": False},
}


def documents(raw):
    """Outage answers are ZIPs with one XML per message; same guards as entsoe_open.documents, larger total."""
    if raw[:4] != b"PK\x03\x04":
        return [raw]
    out, total = [], 0
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        members = archive.infolist()
        if not members or len(members) > base.MAX_ZIP_FILES:
            raise ValueError("zip_members")
        for info in members:
            if info.is_dir() or "/" in info.filename or "\\" in info.filename or info.file_size > base.MAX_XML:
                raise ValueError("zip_member")
            with archive.open(info) as member:
                data = member.read(base.MAX_XML + 1)
            total += len(data)
            if len(data) > base.MAX_XML or total > MAX_UNZIPPED:
                raise ValueError("zip_size")
            out.append(data)
    return out


def number(text):
    if text in (None, ""):
        return None
    value = Decimal(text)
    if not value.is_finite() or value < 0 or value > Decimal(100000):
        raise ValueError("quantity")
    return float(value)


def available(ts, at):
    """MW still available at `at`: the value of the reported block that covers it, or None if no block does."""
    found = None
    whole = [p for p in ts.findall("Available_Period") if len(p.findall("Point")) == 1]
    for p in whole:  # one value for the whole period: true whatever the resolution (P1M, P1Y, clock changes)
        a, b = (base.parse_time(p.findtext("timeInterval/" + k) or "") for k in ("start", "end"))
        value = number(p.findtext("Point/quantity"))
        if a <= at < b and value is not None:
            found = value if found is None else min(found, value)
        ts.remove(p)
    for a, minutes, count, p in base.periods(ts, "Available_Period", RESOLUTIONS, LONGEST):
        if not a <= at < a + timedelta(minutes=minutes * count):
            continue
        slot = (at - a) // timedelta(minutes=minutes) + 1
        points = sorted((int(x.findtext("position") or ""), number(x.findtext("quantity"))) for x in p.findall("Point"))
        # Outage curves are blocks: a value holds until the next reported position.
        held = [v for i, v in points if i <= slot]
        if held and held[-1] is not None:
            found = held[-1] if found is None else min(found, held[-1])
    return found


def parse(raw, doc_type, now):
    """(messages, skipped): {mRID: {"revision", "active", "rows"}} plus the reasons single messages were left out."""
    messages, skipped = {}, Counter()
    for data in documents(raw):
        root = base.xml_root(data)
        if root.tag == "Acknowledgement_MarketDocument":
            continue
        if root.tag != "Unavailability_MarketDocument" or root.findtext("type") != doc_type:
            raise ValueError("document_type")
        try:
            mrid = base.clean_text(root.findtext("mRID"), 80)
            revision = int(root.findtext("revisionNumber") or "0")
            if not mrid:
                raise ValueError("identity")
            message = {"revision": revision, "rows": [],
                       "active": (root.findtext("docStatus/value") or "A05") not in base.INACTIVE_DOC}
            updated = root.findtext("createdDateTime") or ""
            updated = base.stamp(datetime.fromisoformat(updated.replace("Z", "+00:00"))) if updated else None
            for ts in root.findall("TimeSeries"):
                a = base.instant(ts.findtext("start_DateAndOrTime.date"), ts.findtext("start_DateAndOrTime.time"))
                b = base.instant(ts.findtext("end_DateAndOrTime.date"), ts.findtext("end_DateAndOrTime.time"))
                if not a < b:
                    raise ValueError("interval")
                if ts.findtext("quantity_Measure_Unit.name") not in (None, "MAW"):
                    raise ValueError("not_mw")
                kind = KIND.get(ts.findtext("businessType"))
                if not kind:
                    raise ValueError("business_type")
                row = {"kind": kind, "start": base.stamp(a), "end": base.stamp(b), "updated": updated,
                       "mwAvailable": available(ts, max(a, now))}
                if doc_type == "A80":
                    unit = "production_RegisteredResource.pSRType.powerSystemResources."
                    psr = ts.findtext("production_RegisteredResource.pSRType.psrType")
                    row.update(plant=base.clean_text(ts.findtext("production_RegisteredResource.name"), 120),
                               unit=base.clean_text(ts.findtext(unit + "name"), 120),
                               unitEic=base.clean_text(ts.findtext(unit + "mRID"), 40),
                               fuel=power.PSR.get(psr, "Unknown"), mwTotal=number(ts.findtext(unit + "nominalP")))
                else:
                    row["assets"] = [{"eic": base.clean_text(x.findtext("mRID"), 40),
                                      "name": base.clean_text(x.findtext("name"), 120)}
                                     for x in ts.findall("Asset_RegisteredResource")][:20]
                message["rows"].append(row)
        except (ValueError, InvalidOperation) as e:
            skipped[str(e)[:40] if isinstance(e, ValueError) else "number"] += 1
            continue
        if mrid not in messages or revision > messages[mrid]["revision"]:
            messages[mrid] = message
        elif revision == messages[mrid]["revision"]:
            messages[mrid]["rows"] += [r for r in message["rows"] if r not in messages[mrid]["rows"]]
    return messages, skipped


def plan():
    """((section, key), request). Lines are asked for both directions: a message can sit under either one."""
    if PLANTS:
        for area, eic in europe.AREAS.items():
            yield ("plant", area), {"documentType": "A80", "biddingZone_Domain": eic}
    for a, b in europe.BORDERS:
        for src, dst in ((a, b), (b, a)):
            yield ("line", src + ">" + dst), {"documentType": "A78", "out_Domain": europe.AREAS[src],
                                              "in_Domain": europe.AREAS[dst]}


def fetch(params, token, now, reader, late=lambda: False):
    """Every page of one query. A full last page means more messages exist than we read: an error, not a short list."""
    start = now.replace(minute=0, second=0, microsecond=0)
    messages, skipped = {}, Counter()
    for page in range(MAX_PAGES):
        if page and late():
            raise ValueError("time_budget")
        query = {**params, "offset": str(page * PAGE)} if page else params
        raw = reader(query, token, start, start + AHEAD)  # no retry: the next hourly run asks again
        found, missed = parse(raw, params["documentType"], now)
        skipped += missed
        for mrid, m in found.items():
            if mrid not in messages or m["revision"] > messages[mrid]["revision"]:
                messages[mrid] = m
        if len(found) + sum(missed.values()) < PAGE:
            return messages, skipped
    raise ValueError("too_many_messages")


def _kept(previous, now):
    """Last good queries of the previous file, by key, if fetched within KEEP_HOURS."""
    out = {}
    for q in (previous or {}).get("queries", []) if isinstance(previous, dict) else []:
        try:
            age = now - datetime.fromisoformat(q["fetchedAt"].replace("Z", "+00:00"))
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        if q.get("status") == "ok" and timedelta(0) <= age <= timedelta(hours=KEEP_HOURS):
            out[(q["what"], q["key"])] = q
    return out


def fresh(q, now):
    """Fetched within REFRESH_HOURS (less a margin for the hourly job starting a little early)."""
    fetched = datetime.fromisoformat(q["fetchedAt"].replace("Z", "+00:00"))
    return now - fetched < timedelta(hours=REFRESH_HOURS) - timedelta(minutes=15)


def collect(token, now=None, reader=base.read, clock=base.clock, previous=None, workers=WORKERS):
    now = now or datetime.now(timezone.utc)
    jobs, carried = list(plan()), _kept(previous, now)
    # Tried longest ago goes first, so a query that keeps failing cannot hold back the others.
    tried = {(q["what"], q["key"]): q.get("triedAt") or "" for q in (previous or {}).get("queries", [])}
    order = sorted(range(len(jobs)), key=lambda i: (tried.get(jobs[i][0], ""), i))
    deadline, state, lock = clock() + RUN_SECONDS, {"blocked": False}, threading.Lock()

    def run(i):
        key, params = jobs[i]
        if key in carried and fresh(carried[key], now):
            return i, {"status": "fresh"}
        with lock:
            blocked, late = state["blocked"], bool(token) and clock() > deadline
        if not token or blocked or late:
            return i, {"status": "awaiting_token" if not token else "skipped_provider_limit" if blocked
                       else "skipped_time_budget"}
        try:
            messages, skipped = fetch(params, token, now, reader, lambda: clock() > deadline)
            row = {"status": "ok", "fetchedAt": base.stamp(now), "messages": messages}
            return i, {**row, "skipped": dict(skipped)} if skipped else row
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 429):
                with lock:
                    state["blocked"] = True
            return i, {"status": "unavailable", "reason": "http_" + str(int(e.code))}
        except ValueError as e:
            return i, {"status": "unavailable", "reason": str(e)[:40]}  # our own short codes, never response text
        except (InvalidOperation, ET.ParseError, OSError, zipfile.BadZipFile) as e:
            return i, {"status": "unavailable", "reason": type(e).__name__}
        except Exception:
            return i, {"status": "unavailable"}

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        results = dict(pool.map(run, order))

    queries, latest, old = [], {}, {}
    for r in (previous or {}).get("outages", []) if isinstance(previous, dict) else []:
        old.setdefault((r["what"], r["query"]), []).append(r)
    for i, (key, _) in enumerate(jobs):
        what, name = key
        result = results[i]
        q = {"what": what, "key": name, **{k: v for k, v in result.items() if k != "messages"}}
        if result["status"] == "ok":
            messages = result["messages"]
        elif key in carried:
            q = {**carried[key], "carried": True, "lastAttempt": result["status"]}
            messages = {}
            for r in old.get(key, []):
                m = messages.setdefault(r["message"], {"revision": r["revision"], "active": True, "rows": []})
                m["rows"].append({k: v for k, v in r.items() if k not in
                                  ("id", "source", "what", "query", "message", "revision", "zone", "from", "to")})
        else:
            messages = {}
        asked = result["status"] in ("ok", "unavailable")
        q["triedAt"] = base.stamp(now) if asked else tried.get(key) or None
        queries.append(q)
        for mrid, m in messages.items():
            if (what, mrid) not in latest or m["revision"] > latest[(what, mrid)][0]["revision"]:
                latest[(what, mrid)] = (m, name)

    outages, small = [], 0
    complete = sum(q["status"] == "ok" for q in queries)
    for (what, mrid), (m, name) in sorted(latest.items()):
        if not m["active"]:
            continue
        rows = [r for r in m["rows"] if r["end"] > base.stamp(now) and r["start"] < base.stamp(now + AHEAD)]
        for n, r in enumerate(sorted(rows, key=lambda r: (r["start"], r.get("unitEic", "")))):
            row = {"id": f"entsoe:{mrid}" + (f":{n + 1}" if len(rows) > 1 else ""), "source": f"entsoe-{what}s",
                   "what": what, "query": name, "message": mrid, "revision": m["revision"], **r}
            if what == "plant":
                total, left = r["mwTotal"], r["mwAvailable"]
                out = None if total is None or left is None or left > total else round(total - left, 1)
                if out is None or out < LARGE_MW:
                    small += 1
                    continue
                row.update(zone=name, mwOut=out)
            else:
                a, b = name.split(">")
                row.update({"from": a, "to": b, "mwOut": None, "mwTotal": None})
            outages.append(row)
    used = sorted({"entsoe-" + what + "s" for (what, _), _ in jobs})
    sources = [{"id": s, **SOURCES[s], "url": "https://transparency.entsoe.eu/", "termsUrl": base.TERMS,
                "credit": "Source: ENTSO-E Transparency Platform",
                "asOf": max((q["fetchedAt"] for q in queries if q.get("fetchedAt") and s == f"entsoe-{q['what']}s"), default=None)}
               for s in used]
    return {"schemaVersion": 1, "generated": base.stamp(now), "source": base.SOURCE, "sources": sources,
            "window": {"startUtc": base.stamp(now), "endUtc": base.stamp(now + AHEAD)},
            "changes": "Newest active version of each message; UTC. mwAvailable is what the message reports for now, "
                       "or for its start if later. Plants: mwOut = mwTotal - mwAvailable, only reductions of "
                       f"{LARGE_MW} MW or more. Lines: ENTSO-E reports the capacity left on the border, not the "
                       "capacity lost, so mwOut is null. One unit can have several messages: do not add them up.",
            "okQueries": sum(r["status"] == "ok" for r in results.values()), "coveredQueries": complete,
            "leftOutPlantMessages": small,
            "queries": queries, "outages": outages}


def due(previous, now):
    kept = _kept(previous, now)
    return any(key not in kept or not fresh(kept[key], now) for key, _ in plan())


def report(doc):
    print("ENTSO-E outages:", doc["okQueries"], "of", len(doc["queries"]), "queries ok now,", doc["coveredQueries"], "covered;",
          dict(Counter(o["what"] + "/" + o["kind"] for o in doc["outages"])),
          "plant messages under", LARGE_MW, "MW or without capacity:", doc["leftOutPlantMessages"])
    print("  status:", dict(Counter((q["what"], q["status"], q.get("reason", "")) for q in doc["queries"])))
    print("  skipped messages:", {q["key"]: q["skipped"] for q in doc["queries"] if q.get("skipped")})


def build(root=ROOT, probe=None, now=None, reader=base.read):
    now = now or datetime.now(timezone.utc)
    path = root / PATH
    try:
        previous = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        previous = None
    if not probe and not due(previous, now):
        print("ENTSO-E outages: every query is less than", REFRESH_HOURS, "hours old; no request made")
        return None
    doc = collect(os.getenv("STOCKWATCH_ENTSOE_TOKEN", "").strip(), now, reader, previous=previous)
    report(doc)
    text = json.dumps(doc, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n"
    if probe:
        Path(probe).write_text(text, encoding="utf-8")
        return doc
    if doc["okQueries"] == 0:
        raise SystemExit("ENTSO-E outages: nothing collected; previous file kept")
    path.write_text(text, encoding="utf-8")
    catalog = root / "data/dataset-catalog.json"
    d = json.loads(catalog.read_text(encoding="utf-8"))
    d["datasets"] = [x for x in d["datasets"] if x.get("path") != PATH] + [
        {"name": "ENTSO-E outages (plant units of 100 MW or more, main power lines)", "path": PATH,
         "records": len(doc["outages"]),
         "license": "Lines: CC BY 4.0. Plant units: outside ENTSO-E's free re-use list, published with attribution "
                    "under the owner's 19 Dec 2026 decision"}]
    catalog.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return doc


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", metavar="FILE", help="collect once and write only to FILE")
    build(probe=ap.parse_args().probe)
