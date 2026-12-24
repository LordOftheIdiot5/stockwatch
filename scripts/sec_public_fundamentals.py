"""Latest annual US-GAAP figures for tracked listings that file with the SEC.

Reads data/sec-companyfacts/ (already collected by scripts/sec_companyfacts.py from SEC EDGAR,
US public-sector data) and writes data/fundamentals-sec-v1.json in the same shape as the ESEF
summary, so company pages show one "Annual report" card whichever source a company reports to.

Per issuer: the latest fiscal year with an annual (10-K / 20-F / 40-F, 350-380 day) net income
fact; duration facts for exactly that year and balance-sheet facts at its end date. When a value
was reported more than once, the most recently filed one is used; if one filing reports two
different values for the same fact, that fact is left out.
"""
from __future__ import annotations

import json
import sys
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


def _d(v):
    try:
        return date.fromisoformat(str(v))
    except ValueError:
        return None


def pick(values: list[dict]) -> float | None:
    """Most recently filed value; None when that filing reports conflicting values."""
    if not values:
        return None
    latest = max(v["filed"] for v in values)
    vals = {v["value"] for v in values if v["filed"] == latest}
    return next(iter(vals)) if len(vals) == 1 else None


def annual_profile(records: dict) -> dict | None:
    rows = [r for r in records.values() if r.get("form") in ANNUAL_FORMS and r.get("unit") == "USD"
            and isinstance(r.get("value"), (int, float)) and _d(r.get("end")) and r.get("filed")]
    years = []
    for r in rows:
        if r["tag"] == "NetIncomeLoss" and _d(r.get("start")):
            span = (_d(r["end"]) - _d(r["start"])).days + 1
            if 350 <= span <= 380:
                years.append((r["end"], r["start"]))
    if not years:
        return None
    end, start = max(years)
    metrics, used = {}, set()
    for tag, key in DURATION.items():
        vals = [r for r in rows if r["tag"] == tag and r["end"] == end and r.get("start") == start]
        v = pick(vals)
        if v is not None:
            metrics[key] = v
            used |= {(r["accession"], r.get("sourceUrl"), r["filed"]) for r in vals}
    for tag, key in INSTANT.items():
        vals = [r for r in rows if r["tag"] == tag and r["end"] == end and not r.get("start")]
        v = pick(vals)
        if v is not None:
            metrics[key] = v
            used |= {(r["accession"], r.get("sourceUrl"), r["filed"]) for r in vals}
    if "parentNetIncome" not in metrics or "assets" not in metrics:
        return None
    latest = max(used, key=lambda u: u[2])
    return {"periodStart": start, "periodEnd": end, "currency": "USD", "metrics": {k: format(v, "f") if isinstance(v, float) else str(v) for k, v in metrics.items()},
            "filings": [{"url": latest[1], "published": latest[2], "accession": latest[0]}]}


def tracked_ids(root: Path = ROOT) -> set[str]:
    ids = set()
    for name in ("data/listing-coverage-v1.json", "data/grid-listing-expansion-v1.json"):
        try:
            ids |= {r["id"] for r in json.loads((root / name).read_text(encoding="utf-8")).get("records", [])}
        except (OSError, ValueError):
            pass
    return ids


def build(root: Path = ROOT) -> dict:
    index = json.loads((root / "data/sec-companyfacts/index.json").read_text(encoding="utf-8"))
    tracked = tracked_ids(root)
    by_tail = {}
    for t in tracked:
        parts = t.split(":")
        if len(parts) >= 2:
            by_tail.setdefault(":".join(parts[-2:]), set()).add(t)
    companies = []
    for cik, meta in sorted(index.get("issuers", {}).items()):
        ids = set()
        for lid in meta.get("listingIds") or []:
            ids |= ({lid} & tracked) | by_tail.get(":".join(lid.split(":")[-2:]), set())
        if not ids or meta.get("status") != "ok" or not meta.get("path"):
            continue
        doc = json.loads((root / meta["path"]).read_text(encoding="utf-8"))
        prof = annual_profile(doc.get("records") or {})
        if prof:
            companies.append({"listingIds": sorted(ids), "issuerCik": cik, **prof,
                              "source": "SEC EDGAR company facts (US GAAP)", "consolidationVerified": True,
                              "identityMatch": "sec_issuer_listing"})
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
