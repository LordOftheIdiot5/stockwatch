"""V105: source-dated daily coverage and missing-price recovery audit for all listing IDs.

Reads existing published scanner / inventory metadata only. Never fetches quotes,
claims exchange-close certification, copies vendor bars, overwrites the scanner,
or assumes that a dated A/B pair observation is a daily market quote.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone, date
from pathlib import Path

import price_freshness as freshness
from price_freshness import SESSION_BASIS, comparison_date, price_quality, completed_quality, coverage_date
from source_entitlements_v102 import validate as validate_entitlements

ROOT = Path(__file__).resolve().parents[1]


def date_value(value):
    if not isinstance(value, str):
        return None
    try:
        d = date.fromisoformat(value)
    except ValueError:
        return None
    return d.isoformat() if d.isoformat() == value else None


def distinct(values):
    if (not isinstance(values,list) or any(not isinstance(v,str) or not v or v.strip()!=v for v in values)
            or len(values)!=len(set(values))):
        raise ValueError("Invalid or duplicate population IDs")
    return set(values)


def build(coverage, signals, health, entitlements, *, grid=None):
    if (not isinstance(coverage, dict) or coverage.get("schemaVersion") != 1
            or not isinstance(coverage.get("records"), list)
            or not isinstance(signals, dict) or not isinstance(signals.get("companies"), list)
            or not isinstance(health, dict) or not isinstance(entitlements, dict)):
        raise ValueError("Missing required original Stockwatch inputs")
    records = coverage["records"]
    if not 1 <= len(records) <= 5000:
        raise ValueError("Invalid full listing denominator")
    if len({r.get("id") for r in records}) != len(records):
        raise ValueError("Duplicate listing IDs")
    summary = coverage.get("summary") or {}
    if summary.get("listings") != len(records):
        raise ValueError("Published directory total does not match listing rows")

    scan_timestamp = datetime.fromisoformat(signals["generated"].replace("Z", "+00:00"))
    if scan_timestamp.tzinfo is None:
        raise ValueError("Scanner time must have timezone")
    if signals["generated"] != coverage.get("generated"):
        raise ValueError("Directory snapshot must use exact same scan generation")
    price_health = health.get("priceFreshness") or {}
    # Replay old published snapshots with their original comparison rules.
    if price_health.get("basis") not in (None, SESSION_BASIS):
        raise ValueError("Unknown price coverage basis")
    venue_check = price_health.get("basis") == SESSION_BASIS
    if health.get("latestScan", signals["generated"]) != signals["generated"]:
        raise ValueError("Source health belongs to another scan")
    version = signals.get("venueCalendar")
    if (version != price_health.get("calendarVersion") or
            version is not None and (not venue_check or version != getattr(freshness,"CALENDAR_VERSION",None))):
        raise ValueError("Unsupported or inconsistent venue calendar")
    if venue_check and hasattr(freshness,"calendar_enabled") and freshness.calendar_enabled(signals) != bool(version):
        raise ValueError("Ambiguous venue calendar")
    target = coverage_date(signals, scan_timestamp) if venue_check else comparison_date(scan_timestamp)

    def quality_for(row):
        if not venue_check:
            return price_quality(row, target)
        if hasattr(freshness,"calendar_enabled"):
            return completed_quality(row,target,scan_timestamp,calendar=bool(version))
        return completed_quality(row,target,scan_timestamp)

    method = ("Venue majority at scan time with limited December 2026 cash market exceptions" if version
              else "Venue majority at scan time using weekdays only" if venue_check
              else "Legacy UTC weekday comparison at 22:00")
    if venue_check:
        method += ". Unknown venues use the 22:00 UTC weekday estimate. A verified prior move may count during intraday trading"

    if price_health.get("comparisonDate") != target:
        raise ValueError("Source quality day differs from directory scan day")

    # Companies added through onboarding are scanned but sit outside this reviewed cohort.
    baseline = distinct([r["id"] for r in records])
    onboarded = distinct(coverage.get("onboardingExcluded",[]))
    scanner = distinct([r.get("ticker") for r in signals["companies"]])
    if baseline & onboarded or not onboarded <= scanner:
        raise ValueError("Invalid onboarding population")
    extra = None
    if grid is not None:
        if (not isinstance(grid,dict) or grid.get("schemaVersion")!=1 or
                grid.get("baselineInventory")!="data/listing-coverage-v1.json" or
                grid.get("baselineCount")!=len(records) or not isinstance(grid.get("records"),list)
                or not date_value(grid.get("reviewed")) or grid["reviewed"]>scan_timestamp.date().isoformat()):
            raise ValueError("Grid baseline or review date mismatch")
        extra = distinct([r.get("id") if isinstance(r,dict) else None for r in grid["records"]])
        if extra & (baseline | onboarded):
            raise ValueError("Grid population overlaps other listings")
    scanned = [r for r in signals["companies"] if r.get("ticker") not in onboarded]
    quote_by_id = {r["ticker"]: r for r in scanned if r.get("ticker")}
    if len(quote_by_id) != len(scanned):
        raise ValueError("Duplicate monitored quote IDs")
    monitor_ids = {r["id"] for r in records if r.get("group") == "monitored"}
    if monitor_ids != set(quote_by_id):
        raise ValueError("Monitored directory and scanner identity mismatch")

    counts = Counter()
    by_venue = defaultdict(Counter)
    queue = []
    valid_groups = {"monitored", "target", "registry"}
    valid_source_statuses = {"scanner", "pair_observation", "licensed_eod", "missing"}
    for listing in records:
        ident = listing["id"]
        group = listing.get("group")
        venue = listing.get("venue")
        if group not in valid_groups or not isinstance(venue, str) or not venue:
            raise ValueError("Unknown listing group or venue")
        status = listing.get("priceStatus")
        if status not in valid_source_statuses:
            raise ValueError("Unknown price observation classification")
        d = date_value(listing.get("priceDate"))
        if (status == "missing") != (d is None):
            raise ValueError("Missing/date coverage contradiction")
        if d and d > scan_timestamp.date().isoformat():
            raise ValueError("Future price date in research inventory")
        exact = listing.get("identityStatus") == "isin_and_mic" and bool(listing.get("isin")) and bool(listing.get("mic"))
        history = listing.get("licensedHistory") is True
        c = by_venue[venue]
        for slot in (counts, c):
            slot["listings"] += 1
            slot[group] += 1
            if status == "missing":
                slot["missingPrice"] += 1
            else:
                slot["datedPrice"] += 1
            if status == "pair_observation":
                slot["pairOnly"] += 1
            if status == "licensed_eod":
                slot["licensedEod"] += 1
            if d == target:
                slot["targetDatedPrice"] += 1
            if d is not None and d < target:
                slot["olderDatedPrice"] += 1
            if exact:
                slot["exactIdentity"] += 1
            else:
                slot["identityNeedsReview"] += 1
            if history:
                slot["licensedHistory"] += 1
            else:
                slot["historyMissing"] += 1
        quality = None
        if group == "monitored":
            quality = quality_for(quote_by_id[ident])
            c["monitored"+quality.capitalize()] += 1
            counts["monitored"+quality.capitalize()] += 1
        reasons = []
        if status == "missing":
            reasons.append("no_saved_price")
        elif d < target:
            reasons.append("older_than_comparison_date")
        if status == "pair_observation":
            reasons.append("pair_reference_not_daily_series")
        if quality in ("unconfirmed", "no_volume", "unavailable"):
            reasons.append("monitored_source_quality_"+quality)
        if not exact:
            reasons.append("exact_isin_mic_review_required")
        if not history:
            reasons.append("licensed_history_not_connected")
        if reasons:
            queue.append({
                "id": ident, "name": listing.get("name") or ident,
                "venue": venue, "group": group, "lastSavedDate": d,
                "lastSavedKind": status, "quality": quality,
                "reviewedIdentity": exact, "licensedHistory": history,
                "needsSourcePrice": status == "missing",
                "needsDailyVerification": not ((group == "monitored" and quality == "comparable") or (status == "licensed_eod" and d == target)),
                "reasons": reasons
            })
    if counts["datedPrice"] != summary.get("priced") or counts["missingPrice"] != summary.get("missingPrice"):
        raise ValueError("Price counts disagree with published listing inventory")
    if counts["listings"] != counts["datedPrice"] + counts["missingPrice"]:
        raise ValueError("Incomplete price status partition")

    expected_quality = dict(price_health.get("equities") or {})
    all_quotes = {r.get("ticker"): r for r in signals["companies"] if r.get("ticker")}
    for ident in onboarded:  # the daily health counts every watchlist row, onboarded ones included
        key = quality_for(all_quotes.get(ident))
        if isinstance(expected_quality.get(key), int):
            expected_quality[key] -= 1
    for key in ("comparable", "older", "unconfirmed", "no_volume", "unavailable"):
        if counts["monitored"+key.capitalize()] != expected_quality.get(key):
            raise ValueError("Per-company source status disagrees with published daily source health: "+key)

    policies = validate_entitlements(entitlements)["sources"]
    approved = 0
    for item in policies:
        flags = item.get("permissions") or {}
        if (all(flags.get(key) is True for key in ("productionCollection", "privateRetention", "publicDisplay"))
                and all(item["identity"].values())):
            approved += 1

    scorecard = {
        "schemaVersion": 1,
        "generated": signals["generated"],
        "comparisonDate": target,
        "target": "One verified price per listing per local exchange trading session, preserving more frequent feeds",
        "comparisonMethod": method + ". The comparison date is an estimate, not a certified close.",
        "basis": price_health.get("basis") or "legacy-utc",
        "calendarVersion": version,
        "populations": {
            "scanner": len(scanner), "scannerInBaseline": len(scanned),
            "onboardingExcluded": len(onboarded),
            "scannerRetained": sum(r.get("priceStatus")=="retained" for r in signals["companies"]),
            "scannerUnavailable": sum(quality_for(r)=="unavailable" for r in signals["companies"]),
            "gridAdditions": len(extra) if extra is not None else None,
            "expandedDirectory": len(records)+len(onboarded)+len(extra) if extra is not None else None,
        },
        "summary": {
            "listings": counts["listings"],
            "datedPrice": counts["datedPrice"],
            "missingPrice": counts["missingPrice"],
            "targetDatedPrice": counts["targetDatedPrice"],
            "olderDatedPrice": counts["olderDatedPrice"],
            "monitored": counts["monitored"],
            "monitoredComparableHeuristic": counts["monitoredComparable"],
            "monitoredOlder": counts["monitoredOlder"],
            "monitoredNo_volume": counts["monitoredNo_volume"],
            "monitoredUnconfirmed": counts["monitoredUnconfirmed"],
            "monitoredUnavailable": counts["monitoredUnavailable"],
            "pairOnly": counts["pairOnly"],
            "licensedEod": counts["licensedEod"],
            "exactIdentity": counts["exactIdentity"],
            "identityNeedsReview": counts["identityNeedsReview"],
            "licensedHistory": counts["licensedHistory"],
            "historyMissing": counts["historyMissing"],
            "registryAuthorizedCandidateProducts": approved,
            "exchangeCertifiedDailyQuotes": None
        },
        "byVenue": [
            {"venue": venue, **{key: values.get(key, 0) for key in (
                "listings", "monitored", "target", "registry", "datedPrice",
                "targetDatedPrice", "olderDatedPrice", "missingPrice", "pairOnly", "licensedEod",
                "monitoredComparable", "monitoredOlder", "monitoredNo_volume",
                "monitoredUnconfirmed", "monitoredUnavailable",
                "exactIdentity", "identityNeedsReview", "licensedHistory", "historyMissing"
            )}}
            for venue, values in sorted(by_venue.items(), key=lambda x: (-x[1]["missingPrice"], x[0]))
        ],
        "notice": "A dated price is not proof of an exchange-certified daily close or rights to archive/re-distribute quotes. A/B pair references are not full historical series. Counts here do not alter the existing heatmap, fast price scanner, prices or charts."
    }
    queue.sort(key=lambda r: (
        0 if r["needsSourcePrice"] else 1 if r["needsDailyVerification"] else 2,
        0 if r["reviewedIdentity"] else 1,
        r["venue"], r["id"]
    ))
    recovery = {
        "schemaVersion": 1, "generated": signals["generated"],
        "comparisonDate": target, "totalListings": len(records),
        "candidates": queue,
        "unpricedQueue": sum(x["needsSourcePrice"] for x in queue),
        "notice": "Metadata-only operator work queue. No automated vendor queries, no quote source credentials, and no permission to collect or publish market data."
    }
    return scorecard, recovery


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "data/daily-price-coverage-v105.json")
    parser.add_argument("--queue", type=Path, default=ROOT / "data/daily-price-recovery-v105.json")
    args = parser.parse_args()
    def read(path):
        return json.loads((ROOT / path).read_text(encoding="utf-8"))
    summary, queue = build(
        read("data/listing-coverage-v1.json"),
        read("data/signals.json"),
        read("data/source-health.json"),
        read("scripts/source_entitlements_v102.json"),
        grid=read("data/grid-listing-expansion-v1.json") if (ROOT/"data/grid-listing-expansion-v1.json").is_file() else None
    )
    for path, obj in ((args.out, summary), (args.queue, queue)):
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(obj, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")
        temp.replace(path)
    print("V105_DAILY_COVERAGE "+json.dumps({
        "asOf": summary["comparisonDate"],
        "listings": summary["summary"]["listings"],
        "targetDatedPrice": summary["summary"]["targetDatedPrice"],
        "monitoredComparableHeuristic": summary["summary"]["monitoredComparableHeuristic"],
        "missingPrice": summary["summary"]["missingPrice"],
        "queue": len(queue["candidates"]),
        "exchangeCertified": summary["summary"]["exchangeCertifiedDailyQuotes"]
    }, sort_keys=True))


if __name__ == "__main__":
    main()
