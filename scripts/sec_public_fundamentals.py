"""Latest annual US-GAAP figures for tracked listings that file with the SEC.

Reads data/sec-companyfacts/ (already collected by scripts/sec_companyfacts.py from SEC EDGAR,
US public-sector data) and writes data/fundamentals-sec-v1.json in the same shape as the ESEF
summary, so company pages show one "Annual report" card whichever source a company reports to.

Per issuer: the latest fiscal year with an annual (10-K / 20-F / 40-F, 350-380 day) net income
fact, using only metrics and the citation from a single verified filing.
"""
from __future__ import annotations

import json
import math
import re
import sys
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "fundamentals-sec-v1.json"
ANNUAL_FORMS = {"10-K", "10-K/A", "20-F", "20-F/A", "40-F", "40-F/A"}
DURATION = {"Revenues": "revenue", "RevenueFromContractWithCustomerExcludingAssessedTax": "revenueFromContracts",
            "OperatingIncomeLoss": "operatingIncome", "NetIncomeLoss": "parentNetIncome",
            "NetCashProvidedByUsedInOperatingActivities": "operatingCashFlow", "PaymentsToAcquirePropertyPlantAndEquipment": "ppePurchases"}
INSTANT = {"Assets": "assets", "Liabilities": "liabilities", "StockholdersEquity": "parentEquity", "CashAndCashEquivalentsAtCarryingValue": "cash"}
NOTICE = ("Annual figures as reported in each company's 10-K (or 20-F/40-F) under US GAAP, from SEC EDGAR company facts. "
          "Net income and equity are the amounts attributable to the parent company's shareholders. Not investment advice.")


def _d(value):
    try:
        result = date.fromisoformat(value)
        return result if result.isoformat() == value else None
    except (ValueError, TypeError):
        return None


def annual_profile(records: dict, *, cik=None, as_of=None) -> dict | None:
    """One fiscal period, one filing. Never fill gaps from a different accession."""
    rows, years = [], []
    for r in records.values():
        if not isinstance(r, dict) or not isinstance(r.get('form'), str) or r['form'] not in ANNUAL_FORMS or r.get("unit") != "USD":
            continue
        end, start, filed = (_d(r.get(k)) for k in ("end", "start", "filed"))
        if not end or not isinstance(r.get("tag"), str) or r["tag"] not in DURATION | INSTANT:
            continue
        if not filed or filed < end or (as_of and filed > as_of):
            return None
        if r["tag"] in DURATION:
            if not start or not 350 <= (end - start).days + 1 <= 380:
                continue
            if r["tag"] == "NetIncomeLoss":
                years.append((end, start))
        elif r.get("start") not in (None, ""):
            continue
        rows.append(r)
    if not years:
        return None
    end = max(years)[0]
    starts = {s for e, s in years if e == end}
    if len(starts) != 1:
        return None
    start = starts.pop().isoformat()
    rows = [r for r in rows if r["end"] == end.isoformat()
            and (r["tag"] in INSTANT or r["start"] == start)]
    latest = max(r["filed"] for r in rows)
    chosen = [r for r in rows if r["filed"] == latest]
    acc = chosen[0].get("accession")
    if not isinstance(acc, str) or not re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", acc):
        return None
    url = f"https://www.sec.gov/Archives/edgar/data/{int(cik or acc[:10])}/{acc.replace('-', '')}/{acc}-index.htm"
    if any(r.get("accession") != acc or r.get("sourceUrl") != url or r["form"] != chosen[0]["form"]
           for r in chosen) or any(r.get("accession") == acc and r["filed"] != latest for r in rows):
        return None
    metrics = {}
    for tag, key in (DURATION | INSTANT).items():
        values = [r.get("value") for r in chosen if r["tag"] == tag]
        if values and all(type(v) in (float, int) and math.isfinite(v) and v == values[0] for v in values):
            metrics[key] = str(values[0])
    if not {"parentNetIncome", "assets"} <= metrics.keys():
        return None
    return {"periodStart": start, "periodEnd": end.isoformat(), "currency": "USD", "metrics": metrics,
            "filings": [{"url": url, "published": latest, "accession": acc}]}


def _claims(directory, issuers):
    """Match the history panel's listing and explicit single-class member rule."""
    names, owners = defaultdict(set), defaultdict(set)
    for position, company in enumerate(directory["companies"]):
        if company.get("kind") != "listed":
            continue
        ids = company.get("listingIds")
        if not isinstance(ids, list) or not all(isinstance(k, str) and k.strip() == k and k for k in ids):
            continue
        for lid in ids:
            owners[lid].add(position)
            names[lid].add(lid)
        if len(ids) == 1 and isinstance(company.get('members'), list):
            for member in company.get("members", []):
                if isinstance(member, str) and member.startswith("listing:"):
                    names[member[len("listing:"):]].add(ids[0])
    claims, competing = defaultdict(set), defaultdict(set)
    for cik, meta in issuers.items():
        keys = meta.get("listingIds") if isinstance(meta, dict) else None
        if not isinstance(keys, list):
            continue
        for key in keys:
            if not isinstance(key, str) or not key:
                continue
            for lid in names.get(key, ()):
                competing[lid].add(cik)
                if len(names[key]) == len(owners[lid]) == 1:
                    claims[cik].add(lid)
    return claims, competing


def _profile(root, cik, meta):
    path = f"data/sec-companyfacts/{cik}.json"
    if (not re.fullmatch(r"[0-9]{10}", cik) or meta.get("path") != path or meta.get("status") != "ok"
            or type(meta.get("records")) is not int or not 1 <= meta["records"] <= 10000):
        return None, "invalid_index"
    stamp = meta.get("lastSuccess")
    try:
        captured = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        doc = json.loads((root / path).read_text(encoding="utf-8"))
    except (OSError, TypeError, ValueError):
        return None, "unavailable"
    if (captured.isoformat().replace("+00:00", "Z") != stamp or captured > datetime.now(timezone.utc)
            or not isinstance(doc, dict) or doc.get("cik") != cik or doc.get("taxonomy") != "us-gaap"
            or doc.get("lastSuccess") != stamp or not isinstance(doc.get("records"), dict)
            or len(doc["records"]) != meta["records"]):
        return None, "source_mismatch"
    profile = annual_profile(doc["records"], cik=cik, as_of=captured.date())
    return profile, "matched" if profile else "no_verified_annual"


def build(root: Path = ROOT, *, audit=None) -> dict:
    index = json.loads((root / "data/sec-companyfacts/index.json").read_text(encoding="utf-8"))
    directory = json.loads((root / "data/company-directory-v1.json").read_text(encoding="utf-8"))
    if type(index.get("schemaVersion")) is not int or index["schemaVersion"] != 1 or not isinstance(index.get("issuers"), dict):
        raise ValueError("Unsupported SEC index")
    issuers = index["issuers"]
    claims, competing = _claims(directory, issuers)
    companies = []
    for cik, meta in sorted(issuers.items()):
        ids = claims[cik]
        if not ids:
            reason = "no_unique_directory_match"
        elif any(len(competing[lid]) != 1 for lid in ids):
            reason = "conflicting_cik"
        else:
            prof, reason = _profile(root, cik, meta)
            if prof:
                companies.append({"listingIds": sorted(ids), "issuerCik": cik, **prof,
                                  "source": "SEC EDGAR company facts (US GAAP)", "consolidationVerified": True,
                                  "identityMatch": "sec_issuer_listing"})
        if audit is not None:
            audit[cik] = reason
    companies.sort(key=lambda c: c["listingIds"][0])
    return {"schemaVersion": 1, "dataset": "sec-annual-fundamentals", "source": "https://www.sec.gov/search-filings/edgar-application-programming-interfaces",
            "sourceTerms": "SEC EDGAR data is US public-sector information; SEC fair-access limits apply to collection.",
            "notice": NOTICE, "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "companies": companies, "coverage": {"companies": len(companies), "listings": sum(len(c["listingIds"]) for c in companies)}}


def write_if_changed(doc: dict, path: Path = OUT) -> bool:
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = None
    strip = lambda d: {k: v for k, v in (d or {}).items() if k != "generated"}  # noqa: E731
    if old and strip(old) == strip(doc):
        return False
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return True


if __name__ == "__main__":
    doc = build()
    print("SEC_PUBLIC " + json.dumps({**doc["coverage"], "changed": write_if_changed(doc)}))
    sys.exit(0)
