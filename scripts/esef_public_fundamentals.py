"""Publish the annual-report figures the ESEF job already keeps privately.

scripts/esef_bulk_fundamentals.py collects undimensioned IFRS facts from each
tracked issuer's latest ESEF annual report (filings.xbrl.org; its About page
states no restrictions on how the data can be used) into the private R2
archive. This step only READS that archive's current state and writes a
public, source-linked summary for the companies we track:

    data/fundamentals-esef-v1.json

Nothing is recalculated or estimated: the values are the facts as tagged in
the filing, with the period, currency and a link to the filing. The private
archive, its pointer and its daily acquisition are never written to here.
Labels say plainly what is not verified: whether the figures are the group
(consolidated) accounts, and the listing-to-issuer match (exact ISIN, MIC and
FIGI join to the LEI, not reviewed by a person).
"""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

OUT = ROOT / "data" / "fundamentals-esef-v1.json"
METRICS = ("revenue", "revenueFromContracts", "insuranceRevenue", "operatingIncome", "netIncome", "parentNetIncome", "assets", "liabilities", "equity",
           "parentEquity", "cash", "operatingCashFlow", "ppePurchases")
NOTICE = ("Annual figures as tagged by each company in its ESEF annual report (IFRS), taken from filings.xbrl.org. "
          "Only facts without extra dimensions are used, and a figure is kept only when every version of the "
          "report agrees. Whether a figure is the group (consolidated) total is not independently verified. "
          "The listing-to-company match is an exact ISIN, market and FIGI join to the issuer's LEI, not reviewed "
          "by a person. Not investment advice.")
SOURCE_TERMS = "filings.xbrl.org (XBRL International): its About page states there are no restrictions on how the data can be used."


def inventory_ids(root: Path = ROOT) -> set[str]:
    ids = set()
    for name in ("data/listing-coverage-v1.json", "data/grid-listing-expansion-v1.json"):
        try:
            ids |= {r["id"] for r in json.loads((root / name).read_text(encoding="utf-8")).get("records", [])}
        except (OSError, ValueError):
            continue
    return ids


def _day(v) -> date:
    if not isinstance(v, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        raise ValueError("date shape")
    return date.fromisoformat(v)


def project(state: dict, tracked: set[str], *, valid_lei, report_url, numeric) -> dict:
    """Public summary of the private state. Rejects the whole run on any malformed profile."""
    if state.get("schemaVersion") != 1 or not isinstance(state.get("profiles"), list):
        raise ValueError("unexpected private state")
    as_of = _day(state["asOf"])
    companies, seen_leis, seen_ids = [], set(), set()
    for row in state["profiles"]:
        lei = row.get("issuerLei")
        if not valid_lei(lei) or lei in seen_leis:
            raise ValueError("issuer identity")
        seen_leis.add(lei)
        ids = sorted(set(row.get("listingIds") or []) & tracked)
        if not ids:
            continue  # not a company we currently track
        if seen_ids & set(ids):
            raise ValueError("listing claimed by two issuers")
        seen_ids |= set(ids)
        start, end = _day(row["periodStart"]), _day(row["periodEnd"])
        if not 350 <= (end - start).days + 1 <= 380 or end > as_of:
            raise ValueError("annual period")
        if not re.fullmatch(r"[A-Z]{3}", str(row.get("currency"))):
            raise ValueError("currency")
        metrics = {}
        for k, v in (row.get("metrics") or {}).items():
            if k not in METRICS or numeric(v) is None:
                raise ValueError("metric")
            metrics[k] = str(v)
        if not {"assets", "equity"} <= metrics.keys() or not ({"netIncome", "parentNetIncome"} & metrics.keys()):
            raise ValueError("core facts")
        filings = []
        for f in row.get("sourceFilings") or []:
            if not report_url(f.get("jsonUrl")) or not str(f.get("sourceUrl", "")).startswith("https://filings.xbrl.org/filing/"):
                raise ValueError("source link")
            filings.append({"url": f["sourceUrl"], "published": f.get("published"), "available": f.get("availableDate")})
        if not filings:
            raise ValueError("source evidence")
        companies.append({"listingIds": ids, "issuerLei": lei, "periodStart": start.isoformat(), "periodEnd": end.isoformat(),
                          "currency": row["currency"], "metrics": metrics, "filings": filings,
                          "consolidationVerified": False, "identityMatch": "exact_isin_mic_figi_to_lei_unreviewed"})
    companies.sort(key=lambda c: c["listingIds"][0])
    years = {}
    for c in companies:
        y = c["periodEnd"][:4]
        years[y] = years.get(y, 0) + 1
    return {"schemaVersion": 1, "dataset": "esef-annual-fundamentals", "asOf": as_of.isoformat(),
            "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "source": "https://filings.xbrl.org/", "sourceTerms": SOURCE_TERMS, "notice": NOTICE,
            "companies": companies, "coverage": {"companies": len(companies), "listings": len(seen_ids),
                                                 "storedIssuers": len(state["profiles"]), "periodEndYears": years}}


def write_if_changed(doc: dict, path: Path = OUT) -> bool:
    """Rewrite only when the figures change, so the daily run does not churn the repository."""
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = None
    strip = lambda d: {k: v for k, v in (d or {}).items() if k != "generated"}  # noqa: E731
    if old and strip(old) == strip(doc):
        return False
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return True


def main() -> None:
    import boto3
    from botocore.config import Config
    from esef_bulk_fundamentals import load_prior, numeric, report_url
    from gleif_isin_lei import valid_lei
    from private_r2_archive import configuration

    account = configuration(os.environ, smoke_only=True)
    client = boto3.client("s3", endpoint_url=f"https://{account}.r2.cloudflarestorage.com", region_name="auto",
                          aws_access_key_id=os.environ["STOCKWATCH_R2_ACCESS_KEY_ID"],
                          aws_secret_access_key=os.environ["STOCKWATCH_R2_SECRET_ACCESS_KEY"],
                          config=Config(signature_version="s3v4", connect_timeout=15, read_timeout=45, retries={"max_attempts": 2}))
    state = load_prior(client)  # read-only: verifies the pointer, digest and shape
    doc = project(state, inventory_ids(), valid_lei=valid_lei, report_url=report_url, numeric=numeric)
    from esef_publication_hold import hold
    doc = hold(doc)
    changed = write_if_changed(doc)
    print("ESEF_PUBLIC " + json.dumps({**doc["coverage"], "asOf": doc["asOf"], "changed": changed}), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # noqa: BLE001
        print("ESEF_PUBLIC_FAILED " + type(error).__name__, flush=True)
        raise SystemExit(1) from None
