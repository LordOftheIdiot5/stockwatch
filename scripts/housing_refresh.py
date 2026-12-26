"""Renew the seven housing files that were collected once, on 5 December 2026.

    python scripts/housing_refresh.py            read the sources and rewrite data/housing-*.json
    python scripts/housing_refresh.py --check    no network: fail when a committed file is too old

The collectors H117, H120 and H123 already know the four sources and check their answers; this step reuses
them. Each file is on its own: when a source fails or its answer looks wrong, the earlier file stays and the
run ends with an error. Corrections made by the source are taken over and counted in "renewal".
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from time import sleep
from urllib.error import URLError
from urllib.parse import urlencode

import housing_completions_h123 as h123
import housing_income_h120 as h120
import housing_supply_h117 as h117
from housing_completions_projection_h125 import POLICY
from housing_income_projection_h122 import APPROVED

ROOT = Path(__file__).resolve().parents[1]
FILES = {"rents": "housing-rents-h119", "permits": "housing-permits-h119", "income": "housing-income-h122",
         "overburden": "housing-overburden-h122", "FI": "housing-completions-fi-h125", "NO": "housing-completions-no-h125",
         "SE": "housing-completions-se-h125"}
# Days from the start of the newest period until the figures count as too old: the usual delay of each source plus some weeks.
NEWEST = {"rents": 110, "permits": 300, "income": 1150, "overburden": 1150, "FI": 150, "NO": 920, "SE": 920}
RENEWED = 45  # days since the source was last read; the pages use the same number


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def encode(doc) -> bytes:
    return (json.dumps(doc, ensure_ascii=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def request(url, query=None):
    """Three tries: Eurostat now and then refuses a call that works a moment later."""
    for wait in (10, 30, None):
        try:
            return h123.request(url, query)
        except (URLError, TimeoutError):
            if wait is None:
                raise
            sleep(wait)


def eurostat(name: str, now: datetime, get) -> dict:
    if name in h117.SOURCES:
        url = h117.source_url(name)
        raw = get(url)
        doc = h117.normalize(name, json.loads(raw))
    else:
        dataset, variants, _ = h120.SOURCES[name]
        filters = variants[0]
        url = h117.BASE + dataset + "?" + urlencode([("lang", "en"), ("sinceTimePeriod", "2010"), *filters.items(), *(("geo", g) for g in sorted(h117.COUNTRIES))])
        raw = get(url)
        doc = h120.normalize(name, filters, json.loads(raw))
    doc["series"] = [s for s in doc["series"] if s["geo"] in APPROVED]
    doc.pop("missingCells", None)  # counted before the countries were chosen
    doc.update(sourceUrl=url, sourceSha256=digest(raw), missingCountries=sorted(APPROVED - {s["geo"] for s in doc["series"]}),
               attribution=f"Source: Eurostat, {doc['dataset']}, accessed {now.date().isoformat()}.",
               modifications="Nordl selected EU/EFTA national series, normalized the original response and retained source flags. Eurostat is not responsible for this adaptation.",
               sourceDataBrowser=f"https://ec.europa.eu/eurostat/databrowser/view/{doc['dataset']}/default/table?lang=en")
    return doc


def completions(country: str, get) -> dict:
    url, source, _, _ = h123.SOURCES[country]
    policy = POLICY[country]
    metadata = get(url)
    title = json.loads(metadata)["title"]
    query, scope, labels = h123.select(country, json.loads(metadata))
    raw = get(url, query)
    rows, _ = h123.normalize(json.loads(raw), scope, labels)
    groups, names = defaultdict(list), {}
    for row in rows:
        geo, building, period = (row["dimensions"][policy[k]] for k in ("geo", "building", "time"))
        if country == "NO" and geo["code"] != "0":
            continue
        key = (geo["code"], building["code"])
        names[key] = (geo["label"].strip(), building["label"].strip())
        groups[key].append([period["code"], row["count"], row["flag"]])
    series = [{"geo": g, "geoName": names[g, b][0], "building": b, "buildingName": names[g, b][1], "observations": sorted(v)} for (g, b), v in sorted(groups.items())]
    kept = sum(len(s["observations"]) for s in series)
    return {"schemaVersion": 1, "country": country, "source": policy["source"], "sourceTitle": title, "sourceUrl": source, "license": policy["license"],
            "terms": policy["terms"], "frequency": policy["frequency"], "scope": policy["scope"], "sourceSha256": digest(raw), "metadataSha256": digest(metadata),
            "unit": "dwellings", "sourceObservationCount": len(rows), "excludedObservationCount": len(rows) - kept,
            "modifications": "Nordl selected and normalized source-defined geography and building categories. No aggregate counts inferred.", "series": series}


def cells(doc) -> dict:
    out = {}
    for s in doc["series"]:
        for period, value, flag in s["observations"]:
            key = (s["geo"], s.get("building"), period)
            if key in out:
                raise ValueError("a period appears twice")
            out[key] = (value, flag)
    return out


def finish(doc: dict, before: dict, now: datetime) -> dict:
    new, old = cells(doc), cells(before)
    gone = old.keys() - new.keys()
    if {k[:2] for k in old} - {k[:2] for k in new}:
        raise ValueError("a whole series is missing in the answer")
    if len(gone) > len(old) * 0.02:
        raise ValueError("too many earlier figures are missing in the answer")
    doc.update(publication="public_statistical_projection", observationCount=len(new), retrievedAt=now.isoformat(timespec="seconds"),
               renewal={"previous": before["retrievedAt"], "added": len(new.keys() - old.keys()), "removed": len(gone),
                        "corrected": sum(new[k][0] != old[k][0] for k in new.keys() & old.keys())})
    doc["normalizedSha256"] = digest(encode(doc["series"]))
    return doc


def start(period: str) -> date:
    year, rest = int(period[:4]), period[4:].lstrip("-M")
    return date(year, 1, 1) if not rest else date(year, int(rest[1]) * 3 - 2, 1) if rest[0] == "Q" else date(year, int(rest), 1)


def problems(name: str, doc: dict, today: date) -> list[str]:
    out = []
    newest = max(p for _, _, p in cells(doc))
    if (today - start(newest)).days > NEWEST[name]:
        out.append(f"{name}: newest figure is {newest}")
    renewed = doc["retrievedAt"][:10]
    if (today - date.fromisoformat(renewed)).days > RENEWED:
        out.append(f"{name}: last renewed {renewed}")
    return out


def read(name: str, folder: Path) -> dict:
    return json.loads((folder / (FILES[name] + ".json")).read_text(encoding="utf-8"))


def renew(now: datetime, folder: Path, get=request) -> list[str]:
    failed = []
    for name in FILES:
        before = read(name, folder)
        try:
            doc = finish(completions(name, get) if name in POLICY else eurostat(name, now, get), before, now)
            (folder / (FILES[name] + ".json")).write_bytes(encode(doc))
            print("HOUSING", name, max(p for _, _, p in cells(doc)), json.dumps(doc["renewal"]), flush=True)
        except Exception as error:  # one source must not stop the others
            failed.append(f"{name}: {error if type(error) is ValueError else type(error).__name__}")
    return failed


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    now, folder = datetime.now(timezone.utc), ROOT / "data"
    found = [] if parser.parse_args().check else renew(now, folder)
    for name in FILES:
        found += problems(name, read(name, folder), now.date())
    print("HOUSING_RESULT", json.dumps(found or "ok"), flush=True)
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
