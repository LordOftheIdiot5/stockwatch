"""Aggregate monitored quote quality without inventing venue calendars or price rights.

The observation date belongs to the retained scanner row, not necessarily the
latest response from the upstream provider. Venue labels and MICs are only those
supplied by the existing watchlist/scanner; no MIC is guessed from a suffix.
"""
from collections import Counter
from datetime import date
import price_freshness as freshness

QUALITY = ("comparable", "unconfirmed", "older", "no_volume", "unavailable")
AGE = ("targetDate", "oneDay", "twoToThreeDays", "fourToSevenDays", "eightPlusDays", "unknownOrFuture")


def age_bucket(row, target):
    if not row:
        return "unknownOrFuture"
    try:
        day = date.fromisoformat(row["date"])
        delta = (date.fromisoformat(target) - day).days
    except (KeyError, TypeError, ValueError):
        return "unknownOrFuture"
    if delta < 0:
        return "unknownOrFuture"
    if delta == 0:
        return "targetDate"
    if delta == 1:
        return "oneDay"
    if delta <= 3:
        return "twoToThreeDays"
    if delta <= 7:
        return "fourToSevenDays"
    return "eightPlusDays"


def build(snapshot, watchlist, now):
    at = freshness.scan_clock(snapshot, now)
    calendar = getattr(freshness, "snapshot_calendar", freshness.calendar_enabled)(snapshot)
    target = freshness.coverage_date(snapshot, now)
    if calendar:
        span = freshness.calendar_span(calendar) if hasattr(freshness, "calendar_span") else "December 2026"
        method = f"Selected venue holidays and early closes apply in {span}. Other dates use weekdays."
    else:
        method = "This archived scan uses weekdays without holiday adjustments."
    by_ticker = {r["ticker"]: r for r in snapshot.get("companies", []) if r.get("ticker")}
    diag = (snapshot.get("priceDiagnostics") or {}).get("byExchange") or {}
    grouped = {}
    global_ages = Counter()
    mic_provided = 0
    for entry in watchlist.get("tickers", []):
        row = by_ticker.get(entry.get("ticker"))
        venue = (row or {}).get("exchange") or entry.get("exchange") or "Unknown"
        bucket = grouped.setdefault(venue, {
            "name": venue, "tracked": 0, "priced": 0,
            "reported": 0, "retained": 0, "retainedTargetDate": 0,
            "micProvided": 0, "quality": Counter(), "ageCalendarDays": Counter()
        })
        bucket["tracked"] += 1
        if (row or entry).get("mic") or entry.get("mic"):
            bucket["micProvided"] += 1
            mic_provided += 1
        status = freshness.completed_quality(row, target, at, calendar=calendar)
        bucket["quality"][status] += 1
        if row and freshness.number(row.get("close")) and row["close"] > 0:
            bucket["priced"] += 1
            row_status = row.get("priceStatus")
            if row_status in ("reported", "retained"):
                bucket[row_status] += 1
            if row_status == "retained" and row.get("date") == target:
                bucket["retainedTargetDate"] += 1
            age = age_bucket(row, target)
            bucket["ageCalendarDays"][age] += 1
            global_ages[age] += 1
    result = []
    for venue, bucket in sorted(grouped.items()):
        provider = diag.get(venue)
        # A missing diagnostic is unknown, never a fabricated zero.
        bucket["providerOlderSession"] = (int(provider.get("provider_older_session", 0))
                                           if isinstance(provider, dict) else None)
        bucket["providerCurrencyMismatch"] = (int(provider.get("currency_mismatch", 0))
                                              if isinstance(provider, dict) else None)
        bucket["quality"] = {key: bucket["quality"][key] for key in QUALITY}
        bucket["ageCalendarDays"] = {key: bucket["ageCalendarDays"][key] for key in AGE}
        result.append(bucket)
    total = len(watchlist.get("tickers", []))
    return {
        "comparisonDate": target,
        "tracked": total,
        "priced": sum(r["priced"] for r in result),
        "micProvided": mic_provided,
        "micMissing": total - mic_provided,
        "ageCalendarDays": {key: global_ages[key] for key in AGE},
        "byExchange": result,
        "method": ("The comparison date uses the most common completed session at scan time. "
                   f"Each venue is checked separately. Unknown venues use 22:00 UTC. {method} "
                   "Calendar-day ages refer to retained quote dates, not the age of provider HTTP responses. "
                   "MICs are counted only when supplied. Venue identity is not certified. "
                   "Source outcomes describe the current provider response versus retained data.")
    }


def _recovery_partition(snapshot, queue, at):
    """Validate the full directory partition, not the smaller baseline queue."""
    directory = queue["directoryRecovery"]
    stamp = snapshot["generated"]
    if (queue["generated"] != stamp or directory["scannedAt"] != stamp
            or directory.get("status") != "reconciled"
            or type(directory["generation"]) is not int or directory["generation"] < 1):
        raise ValueError("Unreconciled price snapshots")

    def unique(items):
        if (any(type(k) is not str or not k or k != k.strip() for k in items)
                or len(set(items)) != len(items)):
            raise ValueError("Ambiguous listing identity")
        return set(items)

    def rows(group, field="id"):
        unique([item[field] for item in group])
        return {item[field]: item for item in group}

    scan = rows(snapshot["companies"], "ticker")
    history = directory["history"]
    ids = unique(history["connected"] + history["missing"] + history["unknown"])
    missing, excluded, alternate, retained = (
        rows(directory[field]) for field in ("missing", "excluded", "scannerFallbacks", "retained")
    )
    gaps = missing.keys() | excluded.keys()
    if (not scan or len(scan) != snapshot["tickers"] or not scan.keys() <= ids
            or len(ids) != directory["listings"] or len(ids - gaps) != directory["dated"]
            or missing.keys() & excluded.keys() or not gaps <= ids
            or not alternate.keys() <= scan.keys() - gaps or not retained.keys() <= ids - gaps):
        raise ValueError("Inconsistent recovery populations")

    def dated(value):
        day = date.fromisoformat(value)
        return day.isoformat() == value and day <= at.date()

    for key, gap in (missing | excluded).items():
        if gap["scanned"] is not (key in scan):
            raise ValueError("Conflicting scan membership")
        if key in excluded:
            if gap.get("reason") != "delisted" or not dated(gap["effective"]) or not gap.get("source"):
                raise ValueError("Unproven retirement")
        elif gap["observedAt"] != stamp:
            raise ValueError("Mixed gap timestamps")
    for key, row in (alternate | retained).items():
        if (not dated(row["date"]) or any(not isinstance(row[k], str) or not row[k].strip()
                                         for k in ("source", "issuer"))):
            raise ValueError("Unverified observation")
        if key in alternate and (row["source"].strip().casefold() == "scan" or row != alternate[key]):
            raise ValueError("Conflicting alternative observation")
    for ticker, row in scan.items():
        absent = row.get("unavailable") is True and row.get("priceStatus") == "unavailable"
        if absent != (ticker in gaps or ticker in alternate) or (absent and row.get("close") is not None):
            raise ValueError("Unreconciled scanner fallback")
        if ticker in missing:
            for field in ("isin", "mic"):
                if row.get(field) and missing[ticker].get(field) != row[field]:
                    raise ValueError("Conflicting instrument")
        if ticker not in alternate:
            prior = retained.get(ticker)
            if (bool(prior) != (row.get("priceStatus") == "retained")
                    or prior and (prior["source"] != "Scan" or prior["date"] != row.get("date"))):
                raise ValueError("Conflicting retained observation")
    return scan, missing, excluded, alternate, retained


def review_price_gaps(snapshot, queue, now):
    """Private same-scan review. No common-date, publication or trading gate changes."""
    from datetime import datetime

    at = datetime.fromisoformat(snapshot["generated"].replace("Z", "+00:00"))
    if not at.tzinfo or not now.tzinfo or at > now or "venueCalendar" not in snapshot:
        raise ValueError("Unverified scan time or calendar")
    scan, missing, excluded, alternate, retained = _recovery_partition(snapshot, queue, at)
    watch = {"tickers": [{"ticker": k} for k in scan]}
    review = freshness.review_venue_coverage(snapshot, watch, {}, now)
    common = review["comparison"]["comparisonDate"]
    if queue["comparisonDate"] != common or snapshot["marketComparisonDate"] != common:
        raise ValueError("Conflicting comparison dates")

    def reviewed_calendar(detail):
        version = snapshot["venueCalendar"]
        session = date.fromisoformat(detail["sessionDate"])
        venue = detail["exchange"]
        if (session.year, session.month) == (2026, 12):
            if venue in freshness.CLOSED_DAYS:
                return True
            if version in freshness.YEAR_END_VERSIONS and venue in freshness.DECEMBER_ADDITIONS:
                return True
        if (session.year, session.month) == (2027, 1):
            if version in freshness.YEAR_END_VERSIONS and venue in freshness.JANUARY_CLOSED:
                return True
        return (version == freshness.CALENDAR_VERSION and venue in
                freshness.ADDITIONAL_CLOSURES.get((session.year, session.month), {}))

    def classify(detail):
        ticker = detail["ticker"]
        row = scan[ticker]
        if ticker in excluded:
            return "inactive"
        if ticker in missing:
            return "missing"
        if ticker in alternate:
            # These dates are display evidence only. A scan-day file may
            # contain a prior observation. Never infer freshness or a return.
            if ticker in retained:
                return "fallback_retained"
            if alternate[ticker]["date"] < common:
                return "fallback_older"
            return "evidence_elsewhere"
        status = detail["venueStatus"]
        if ticker in retained:
            return "older" if status == "older" else "retained"
        if (row.get("priceStatus") != "reported" or row.get("priceObservedAt") != snapshot["generated"]
                or row.get("unavailable") or not freshness.number(row.get("close")) or row["close"] <= 0):
            return "unconfirmed"
        if status == "unknown_venue" or not reviewed_calendar(detail):
            # A regular hours table alone does not establish holiday sessions.
            return "calendar_unknown"
        if status == "completed":
            if (row.get("comparisonEligible") is True and row.get("sessionComplete") is True
                    and row.get("currency")):
                return "venue_current"
            return "unconfirmed"
        return status

    details = [{"ticker": d["ticker"], "comparison": d["comparison"], "reason": classify(d),
                "sessionDate": d["sessionDate"], "retained": d["ticker"] in retained,
                "alternativeDate": alternate.get(d["ticker"], {}).get("date"),
                "alternativeSource": alternate.get(d["ticker"], {}).get("source")}
               for d in review["rows"]]
    counts = Counter(d["reason"] for d in details)
    return dict(publicPublication=False, scannedAt=snapshot["generated"], comparisonDate=common,
                comparison=review["comparison"]["equities"], scanner=dict(sorted(counts.items())),
                directory=dict(missing=len(missing), inactive=len(excluded), evidenceElsewhere=counts["evidence_elsewhere"],
                               fallbackOlder=counts["fallback_older"], fallbackRetained=counts["fallback_retained"],
                               missingOutsideScan=len(missing.keys() - scan.keys()), retained=len(retained)),
                laterVenueCurrent=sum(d["reason"] == "venue_current" and d["sessionDate"] > common for d in details),
                rows=details)


# PRICE20. Offline selection metadata only. Use the same local join as V105
# rather than claiming all observations in a provider file were selected.
def _selected_dates():
    import json
    import subprocess
    from pathlib import Path

    program = """
import {readFileSync} from 'node:fs';
import {universe} from './sw2/common-v2.js';
import {priceFiles, priceScope} from './sw2/stockwatch-v2.js';
const d = Object.fromEntries(Object.entries(priceFiles).map(([k,path]) =>
    [k, JSON.parse(readFileSync(path, 'utf8'))]));
const a = priceScope(d);
if (!a || d.context.generated !== a.scannedAt) throw Error("Mixed price snapshots");
const missing = new Set(a.missing.map(x => x.id));
const rows = universe(d).filter(r => !missing.has(r.id)).map(r => {
    const observation = r.c || r.ms;
    return {id:r.id, issuer:r.issuer.id, date:observation.date,
            source:r.c ? 'Scan' : observation.src || 'Other end-of-day',
            retained:observation.priceStatus === 'retained'};
});
console.log(JSON.stringify({scannedAt:a.scannedAt,generation:a.generation,
                            payloadHash:d.issuersV1.payloadHash,rows,
                            membership:d.issuersV1.companies.map(c=>[c.id,c.kind,c.listingIds])}));
"""
    raw = subprocess.run(["node", "--input-type=module", "-e", program], cwd=Path(__file__).resolve().parents[1],
                         capture_output=True, check=True, timeout=30)
    return json.loads(raw.stdout)


def review_price_routes(snapshot, queue, now, *, score, directory, news, unlisted):
    """Private per-listing actions. News is a separate dated route, never proof of a price."""
    from datetime import datetime
    from daily_price_coverage_v105 import distinct, review_directory_gaps

    review = review_price_gaps(snapshot, queue, now)
    maintained = queue["directoryRecovery"]
    selected = _selected_dates()
    inventory = score["directory"]
    stamp = snapshot["generated"]
    generation = maintained["generation"]
    payload = directory["payloadHash"]
    if (inventory.get("status") != "reconciled" or score["generated"] != stamp
            or inventory["scannedAt"] != stamp or selected["scannedAt"] != stamp
            or score["comparisonDate"] != review["comparisonDate"]
            or score["calendarVersion"] != snapshot["venueCalendar"]
            or any(section["generation"] != generation for section in
                   (inventory, selected, directory, directory["coverage"], news["official"]))
            or not isinstance(payload, str) or len(payload) != 64 or selected["payloadHash"] != payload or news["official"]["payloadHash"] != payload):
        raise ValueError("Mixed price and directory evidence")

    companies = directory["companies"]
    distinct([r["id"] for r in companies])
    if selected["membership"] != [[c["id"], c["kind"], c["listingIds"]] for c in companies]:
        raise ValueError("Company membership changed")
    ids = distinct([key for r in companies for key in r["listingIds"]])
    owner = {key: r["id"] for r in companies for key in r["listingIds"]}
    history = maintained["history"]
    scanned = {row["ticker"]: row for row in review["rows"]}
    unlisted_ids = set()
    for row in companies:
        if row["kind"] == "unlisted" and row["id"].startswith("unlisted:") and row["listingIds"] == []:
            unlisted_ids.add(row["id"][9:])
        elif row["kind"] != "listed" or not row["listingIds"] or row["id"].startswith("unlisted:"):
            raise ValueError("Invalid company or listing")
    declared = directory["coverage"]
    if (declared["total"] != len(companies) or declared["unlisted"] != len(unlisted_ids)
            or declared["listed"] != len(companies) - len(unlisted_ids)
            or inventory["listed"] != declared["listed"]
            or ids != set(history["connected"] + history["missing"] + history["unknown"])
            or len(companies) != inventory["companies"] or len(ids) != inventory["listings"]
            or len(unlisted_ids) != inventory["unlisted"] or len(scanned) != inventory["scanned"]):
        raise ValueError("Wrong price universe")

    # These independent queues may run later than the price scan. Count
    # membership only, never successful searches, named references or articles.
    rotating = ids - scanned.keys()
    if (distinct(news["rotation"]) != rotating or set(news["queries"]) != rotating
            or news["listings"] != len(rotating) or distinct(unlisted["rotation"]) != unlisted_ids
            or set(unlisted["coverage"]) != unlisted_ids):
        raise ValueError("Mixed news populations")
    for when in (news["generated"], unlisted["attemptedAt"]):
        at = datetime.fromisoformat(when.replace("Z", "+00:00"))
        if not at.tzinfo or at > now:
            raise ValueError("Unverified news timestamp")

    gap_report = review_directory_gaps(maintained)
    actions = {r["id"]: r for r in gap_report["rows"]}
    retained = {r["id"]: r for r in maintained["retained"]}
    fallback = {r["id"]: r for r in maintained["scannerFallbacks"]}
    observations = {r["id"]: r for r in selected["rows"]}
    if (distinct([r["id"] for r in selected["rows"]]) != ids - actions.keys()
            or len(actions) != inventory["missing"] or len(fallback) != inventory["filledElsewhere"]
            or len(observations) != inventory["dated"] or len(retained) != inventory["retained"]):
        raise ValueError("Incomplete selected dates")
    by_source = Counter()
    signal_dates = {r["ticker"]: r.get("date") for r in snapshot["companies"]}
    for key, row in observations.items():
        is_scan = key in scanned and key not in fallback
        if (row["issuer"] != owner[key] or row["retained"] is not (key in retained)
                or date.fromisoformat(row["date"]).isoformat() != row["date"] or row["date"] > stamp[:10]
                or not isinstance(row["source"], str) or not row["source"].strip()
                or (row["source"] == "Scan") != is_scan
                or (is_scan and row["date"] != signal_dates[key])
                or any(row[k] != record[k] for record in (fallback.get(key), retained.get(key))
                       if record for k in ("source", "issuer", "date"))):
            raise ValueError("Conflicting selected observation")
        by_source[row["source"], row["date"]] += 1
    if by_source != {(s, d): n for s, dates in inventory["sourceDates"].items() for d, n in dates.items()}:
        raise ValueError("Wrong source dates")

    groups = {owner[key] for key in observations}
    for gap in maintained["missing"] + maintained["excluded"]:
        if gap["issuer"] != owner[gap["id"]] or gap["otherClassPriced"] is not (gap["issuer"] in groups):
            raise ValueError("Conflict between classes")
    if (len(groups) != inventory["pricedCompanies"]
            or inventory["noPricedClass"] != inventory["listed"] - len(groups)):
        raise ValueError("Inconsistent priced company count")

    def listing(key):
        scan = scanned.get(key, {})
        alt = observations.get(key, {})
        gap = actions.get(key, {})
        state = scan.get("reason")
        if not state:
            if gap:
                state = "inactive" if gap["hold"] == "retired" else "missing"
            else:
                state = "retained_elsewhere" if alt["retained"] else "dated_elsewhere"
        return dict(id=key, newsRoute="scanner" if scan else "rotation", status=state,
                    comparison=scan.get("comparison"), source=alt.get("source"), date=alt.get("date"),
                    retained=alt.get("retained", False), hold=gap.get("hold"), nextCheck=gap.get("nextCheck"))

    rows = []
    for company in companies:
        keys = company["listingIds"]
        rows.append(dict(id=company["id"], kind=company["kind"], listings=[listing(k) for k in keys],
                         datedClasses=sum(k in observations for k in keys),
                         newsOnly=not keys))
    return dict(publicPublication=False, scannedAt=stamp, generation=generation,
                notice="News routes are not search successes. Dated classes do not prove current prices or rights.",
                comparison=review["comparison"], scanner=review["scanner"],
                laterVenueCurrent=review["laterVenueCurrent"], gapActions=gap_report["counts"],
                newsRoutes=dict(scanner=len(scanned), rotation=len(rotating), unlisted=len(unlisted_ids),
                                rotationAt=news["generated"], unlistedAt=unlisted["attemptedAt"]),
                coverage=dict(companies=len(rows), listed=len(rows)-len(unlisted_ids), listings=len(ids),
                              dated=len(observations), pricedCompanies=len(groups),
                              multipleListings=sum(len(r["listings"]) > 1 for r in rows),
                              partialCoverage=sum(0 < r["datedClasses"] < len(r["listings"]) for r in rows),
                              **review["directory"]), rows=rows)
