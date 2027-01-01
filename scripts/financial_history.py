"""V54: append source-linked financial/identity revisions to the V46 private warehouse.

No network requests, inferred split adjustments, unlicensed equity bars or public data export.
Only existing repository reference/filing/event inputs and optional operator-reviewed filing batches.
"""
from __future__ import annotations
import argparse,json,sqlite3
import re
from datetime import date, timedelta
from contextlib import closing
from decimal import Decimal, InvalidOperation
from collections import defaultdict
from pathlib import Path
from research_assets import ROOT, read, digest, canon, finite, https, day, now

METRICS={"revenue","operatingIncome","adjustedOperatingIncome","netIncome","eps","dividendPerShare","marketCap","pe","pb","dividendYield","freeCashFlow","totalAssets","totalLiabilities","cash","totalDebt","equity","operatingCashFlow","capitalExpenditure","grossProfit"}

def filing(subject,x):
    if not isinstance(subject,str) or not subject or not isinstance(x,dict) or not day(x.get("asOf")) or not https(x.get("sourceUrl")):return None
    if not isinstance(x.get("period"),str) or not x["period"].strip() or not isinstance(x.get("currency"),str) or len(x["currency"])!=3 or not x["currency"].isupper():return None
    published=x.get("published")
    if published is not None and (not day(published) or published<x["asOf"]):return None
    metrics={k:v for k,v in (x.get("metrics") or {}).items() if k in METRICS and finite(v)}
    if not metrics:return None
    return dict(subject=subject,asOf=x["asOf"],period=x["period"],currency=x["currency"],published=published,sourceUrl=x["sourceUrl"],sourceName=x.get("sourceName"),metrics=metrics)

def identity(x):
    if not isinstance(x,dict) or not x.get("ticker") or not x.get("name"):return None
    out={k:x[k] for k in ("ticker","name","isin","mic","exchange","marketSegment","previousTicker","previousIsin","effectiveDate","historyPolicy","evidence","corporateActionSource") if x.get(k) is not None}
    if not https(out.get("evidence")):out.pop("evidence",None)
    if not https(out.get("corporateActionSource")):out.pop("corporateActionSource",None)
    if not day(out.get("effectiveDate")):out.pop("effectiveDate",None)
    return out

def event(x):
    if not isinstance(x,dict) or not x.get("ticker") or not day(x.get("date")) or not https(x.get("sourceUrl")) or not x.get("type"):return None
    # Retain explicit source status; provisional calendar records are not completed actions.
    return {k:x[k] for k in ("ticker","date","type","label","title","status","sourceUrl","confidence") if k in x}

def _text(x):
    return isinstance(x, str) and bool(x) and x == x.strip()


def _source(url):
    try:
        return _text(url) and https(url)
    except ValueError:
        return False


def _isin(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}\d", value)


def _number(value):
    if type(value) not in (int, float, str):
        return False
    try:
        return Decimal(str(value)).is_finite()
    except (InvalidOperation, ValueError):
        return False


def _security(row):
    """Listing ID identifies the share class. Never substitute a ticker or name."""
    listing, isin, mic, currency = (row.get(k) for k in ("listingId", "isin", "mic", "currency"))
    if (_text(listing) and _isin(isin)
            and isinstance(mic, str) and re.fullmatch(r"[A-Z0-9]{4}", mic)
            and isinstance(currency, str) and re.fullmatch(r"[A-Z]{3}", currency)):
        return listing, isin, mic, currency


def _lei(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Z0-9]{18}\d{2}", value)


def _statement_counts(rows, cutoff, counts, candidates=None):
    # A single ESEF row can combine several filing versions. Its facts cannot
    # be used before every contributing receipt was published AND available.
    periods = defaultdict(lambda: defaultdict(list))
    claims = defaultdict(set)
    for row in rows:
        if not isinstance(row, dict):
            counts["withheld_statements"] += 1
            continue
        lei, start, end, currency = (row.get(k) for k in ("issuerLei", "periodStart", "periodEnd", "currency"))
        filings, listings, metrics = row.get("filings"), row.get("listingIds"), row.get("metrics")
        if not (_lei(lei) and day(start) and day(end) and start <= end <= cutoff
                and isinstance(currency, str) and re.fullmatch("[A-Z]{3}", currency)
                and isinstance(listings, list) and listings and all(map(_text, listings))
                and isinstance(metrics, dict) and metrics and isinstance(filings, list) and filings
                and all(isinstance(f, dict) and _source(f.get("url")) and day(f.get("published"))
                        and day(f.get("available")) and end <= f["published"] <= f["available"] <= cutoff
                        for f in filings)):
            counts["withheld_statements"] += 1
            continue
        if candidates is not None or row.get("identityMatch") == "reviewed":
            for listing in listings:
                claims[listing].add(lei)
        if not all(_text(k) and _number(v) for k, v in metrics.items()):
            counts["withheld_statements"] += 1
            continue
        facts = tuple(sorted((k, Decimal(str(v))) for k, v in metrics.items()))
        vintage = max(f["available"] for f in filings)
        periods[lei, start, end, currency][vintage].append((facts, row))

    links = defaultdict(set)
    for (lei, start, end, currency), history in periods.items():
        latest = history[max(history)]
        if len({facts for facts, _ in latest}) > 1:
            counts["conflicting_periods"] += 1
            continue
        counts["issuer_periods"] += 1
        counts["revised_periods"] += int(len(history) > 1)
        classes = {key for _, row in latest for key in row["listingIds"]}
        counts["listing_references"] += len(classes)
        if candidates is not None:
            for key in classes:
                if claims[key] == {lei}:
                    candidates[key].add(lei)
        counts["unverified_consolidation"] += int(any(
            row.get("consolidationVerified") is not True for _, row in latest))
        if any(row.get("identityMatch") != "reviewed" for _, row in latest):
            counts["unreviewed_periods"] += 1
        elif all(row.get("consolidationVerified") is True for _, row in latest):
            for key in classes:
                if claims[key] == {lei}:
                    links[key].add(lei)
    return links


def audit_history(*, as_of, closes=(), identities=(), actions=(), statements=()):
    """Offline evidence counts only. No adjustment, per-share allocation or storage.

    Pass decoded close and ESEF rows. Optional reviewed identity intervals use
    listingId, isin, mic, currency, issuerLei, validFrom, validTo (inclusive),
    available and evidence. Actions require a dated, completed source record.
    Unknown or ambiguous evidence cannot establish a cross-dataset match.
    """
    if not day(as_of):
        raise ValueError("Expected an ISO calendar date")
    counts = dict.fromkeys((
        "raw_closes", "adjusted_closes", "unknown_closes", "invalid_closes",
        "duplicate_closes", "conflicting_closes", "conflicting_securities",
        "withheld_identities", "unmatched_closes", "matched_closes",
        "action_boundaries", "uncertain_actions", "completed_splits",
        "issuer_periods", "listing_references", "revised_periods", "conflicting_periods",
        "withheld_statements", "unreviewed_periods", "unverified_consolidation",
    ), 0)
    links = _statement_counts(statements, as_of, counts)
    anchors = defaultdict(list)
    for row in identities:
        if not isinstance(row, dict):
            counts["withheld_identities"] += 1
            continue
        key = _security(row)
        start, end = row.get("validFrom"), row.get("validTo")
        if not (key and row.get("reviewed") is True and _lei(row.get("issuerLei"))
                and day(start) and start <= as_of and (end is None or day(end) and end >= start)
                and day(row.get("available")) and row["available"] <= as_of and _source(row.get("evidence"))):
            counts["withheld_identities"] += 1
            continue
        anchors[key[0]].append((start, end or as_of, key, row["issuerLei"]))

    # Never carry a predecessor close into a successor series, or treat a
    # tentative announcement as proof that a split was applied.
    boundaries = defaultdict(set)
    uncertain, successors, predecessors = set(), {}, {}
    for row in actions:
        if not isinstance(row, dict):
            counts["uncertain_actions"] += 1
            continue
        key, effective = _security(row), row.get("effectiveDate")
        if ((day(row.get("available")) and row["available"] > as_of)
                or (day(effective) and effective > as_of)):
            continue
        kind, ratio = row.get("type"), row.get("factor")
        valid = (key and row.get("status") == "completed" and day(effective)
                 and day(row.get("available")) and _source(row.get("corporateActionSource")))
        if valid and kind == "split" and finite(ratio) and ratio > 0 and ratio != 1:
            boundaries[key[0], effective].add((key, kind, ratio))
        elif (valid and kind == "transition" and _text(row.get("previousTicker"))
              and _isin(row.get("previousIsin")) and row["previousIsin"] != key[1]
              and row.get("historyPolicy") == "separate_predecessor_security"):
            boundaries[key[0], effective].add((key, kind, row["previousIsin"], row["previousTicker"]))
        else:
            counts["uncertain_actions"] += 1
            if _text(row.get("listingId")):
                uncertain.add(row["listingId"])
    for (listing, effective), evidence in boundaries.items():
        if len(evidence) != 1:
            uncertain.add(listing)
            counts["uncertain_actions"] += 1
            continue
        key, kind, value, *_ = next(iter(evidence))
        counts["action_boundaries"] += 1
        if kind == "split":
            counts["completed_splits"] += 1
        else:
            # A change in the venue or quote currency cannot move a successor
            # ISIN's start date backwards.
            successors[key[1]] = max(effective, successors.get(key[1], effective))
            predecessors[value] = min(effective, predecessors.get(value, effective))

    securities, quotes = defaultdict(set), defaultdict(list)
    for row in closes:
        if not isinstance(row, dict):
            counts["invalid_closes"] += 1
            continue
        key, session, value = _security(row), row.get("date"), row.get("close")
        flag, source = row.get("adjusted"), row.get("sourceUrl")
        if not (key and day(session) and session <= as_of and _source(source)
                and finite(value) and value > 0 and row.get("sessionComplete", True) is True
                and (flag is None or type(flag) is bool)
                and ("available" not in row or day(row["available"]) and session <= row["available"] <= as_of)):
            counts["invalid_closes"] += 1
            continue
        basis = "unknown" if flag is None else "adjusted" if flag else "raw"
        securities[key[0], session].add(key)
        quotes[key, session, source, basis].append((value, row.get("sessionComplete") is True and "available" in row))
    for (key, session, source, basis), values in quotes.items():
        listing = key[0]
        if len(securities[listing, session]) != 1:
            counts["conflicting_securities"] += 1
            continue
        if len({v for v, _ in values}) != 1:
            counts["conflicting_closes"] += 1
            continue
        counts["duplicate_closes"] += len(values) - 1
        counts[basis + "_closes"] += 1
        candidates = {(security, lei) for first, last, security, lei in anchors[listing]
                      if first <= session <= last}
        matched = (basis != "unknown" and listing not in uncertain and len(candidates) == 1
                   and all(confirmed for _, confirmed in values)
                   and session >= successors.get(key[1], session)
                   and (key[1] not in predecessors or session < predecessors[key[1]])
                   and len(links[listing]) == 1 and (key, next(iter(links[listing]))) in candidates)
        counts["matched_closes" if matched else "unmatched_closes"] += 1
    return counts


def _registry_matches(coverage, registry, cutoff):
    """Match one FIGI, ISIN and listing MIC. The MIC is not a trading venue receipt."""
    def grouped(rows, key):
        groups = defaultdict(list)
        for row in rows:
            if isinstance(row, dict) and _text(row.get(key)):
                groups[row[key]].append(row)
        return groups

    listings = grouped(coverage, "id")
    known = (r for r in registry if isinstance(r, dict)
             and not (day(r.get("checkedAt")) and r["checkedAt"] > cutoff))
    for key, group in grouped(known, "listingId").items():
        if len(group) != 1 or len(listings[key]) != 1:
            continue
        r, line = group[0], listings[key][0]
        if (r.get("status") == "verified" and _lei(r.get("lei"))
                and day(r.get("checkedAt")) and r["checkedAt"] <= cutoff
                and _text(r.get("figi")) and r["figi"] == line.get("figi")
                and _isin(r.get("isin")) and r["isin"] == line.get("isin")
                and _text(r.get("registryMic")) and r["registryMic"] == line.get("mic")
                and _security(dict(r, mic=r["registryMic"]))):
            yield key, r


def _snapshot_days(snapshots, cutoff, counts):
    def valid_previous(prev, stamp):
        return (isinstance(prev, dict) and set(prev) == {"date", "close"}
                and day(prev.get("date")) and prev["date"] < stamp
                and finite(prev.get("close")) and prev["close"] > 0)

    observations = defaultdict(list)
    days = set()
    for doc in snapshots:
        if not isinstance(doc, dict):
            continue
        for bucket in ("rows", "retained"):
            for row in doc.get(bucket) or ():
                if not isinstance(row, dict):
                    continue
                key, stamp = row.get("listingId"), row.get("date")
                if not (_text(key) and day(stamp) and stamp <= cutoff):
                    counts["invalid_rows"] += 1
                    continue
                if day(row.get("available")) and row["available"] > cutoff:
                    continue
                days.add((key, stamp))
                isin = row.get("inventoryIsin", row.get("isin"))
                mic, currency = row.get("mic"), row.get("currency")
                url = row.get("sourceUrl", doc.get("sourceUrl"))
                source = doc.get("source")
                retained = bucket == "retained" or row.get("priceStatus") == "retained"
                if not (_text(source) and _source(url) and _text(mic) and _text(currency)
                        and re.fullmatch("[A-Z0-9]{4}", mic) and re.fullmatch("[A-Z]{3}", currency)
                        and (isin is None or _isin(isin)) and row.get("isin", isin) == isin
                        and all(type(row[k]) is bool for k in ("adjusted", "sessionComplete") if k in row)
                        and (row.get("volume") is None or finite(row["volume"]) and row["volume"] >= 0)
                        and finite(row.get("close")) and row["close"] > 0
                        and ("available" not in row or day(row["available"]) and stamp <= row["available"] <= cutoff)):
                    counts["invalid_rows"] += 1
                    observations[key, stamp].append(None)
                    continue
                # A nested previous price shares the security and source, not
                # the parent's volume, availability, session or basis flags.
                context = (source, mic, isin, currency, row.get("executionMic"))
                observations[key, stamp].append((context, row["close"], row, retained))
                prev = row.get("previous")
                if prev is None:
                    continue
                if not valid_previous(prev, stamp):
                    counts["invalid_previous"] += 1
                    continue
                days.add((key, prev["date"]))

    # Resolve newer days first. A disputed parent cannot contribute an
    # orphaned previous price. Reconcile nested observations with standalone rows.
    for key, stamp in sorted(days, reverse=True):
        items = observations[key, stamp]
        if not items:
            continue
        parents = [item[2:] for item in items if item and item[2]]
        if (None in items or any(item[:2] != items[0][:2] for item in items)
                or any(parent != parents[0] or
                       valid_previous(parent[0].get("previous"), stamp) !=
                       valid_previous(parents[0][0].get("previous"), stamp) for parent in parents)):
            counts["conflicting_days"] += 1
            continue
        counts["listing_days"] += 1
        counts["duplicates"] += len(items) - 1
        if not parents:
            counts["previous_days"] += 1
            continue
        row, held = parents[0]
        prev = row.get("previous")
        if valid_previous(prev, stamp):
            observations[key, prev["date"]].append((items[0][0], prev["close"], None, False))
        counts["parent_days"] += 1
        counts["retained"] += int(held)
        counts["zero_volume"] += int(finite(row.get("volume")) and row["volume"] == 0)
        counts["missing_volume"] += int(row.get("volume") is None)
        counts["cboe_alternate_book"] += int(items[0][0][0] == "Cboe Europe")
        counts["unknown_basis"] += int(type(row.get("adjusted")) is not bool)
        counts["no_session_confirmation"] += int(row.get("sessionComplete") is not True)
        counts["missing_availability"] += int("available" not in row)
        yield key, stamp, items[0][0]


def _sec_receipts(companies, archive, cutoff):
    # Recover publication timestamps only. EDGAR acceptance is not evidence
    # of when a downstream dataset was available.
    index = defaultdict(list)
    for item in archive:
        if isinstance(item, dict) and day(item.get("filingDate")) and item["filingDate"] > cutoff:
            continue
        if isinstance(item, dict) and _text(item.get("sourceAccession")):
            index[item["sourceAccession"]].append(item)
    matched = set()
    for company in companies:
        if not isinstance(company, dict) or not re.fullmatch(r"[0-9]{10}", str(company.get("issuerCik"))):
            continue
        for f in company.get("filings") or ():
            if not isinstance(f, dict) or not _text(f.get("accession")):
                continue
            hits = index[f["accession"]]
            if len(hits) != 1:
                continue
            x = hits[0]
            moment = x.get("published")
            if (x.get("sourceFeed") == "sec_edgar" and x.get("match") == "issuer_code"
                    and x.get("regulatory") is True and x.get("sourceIssuer") == company["issuerCik"]
                    and _source(f.get("url")) and f["url"].startswith("https://www.sec.gov/Archives/")
                    and x.get("url") == f["url"] and day(f.get("published"))
                    and x.get("filingDate") == f["published"] <= cutoff
                    and day(company.get("periodEnd")) and company["periodEnd"] <= f["published"]
                    and _text(moment) and moment[:10] == f["published"]
                    and re.fullmatch(r"T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\dZ", moment[10:])):
                matched.add(f["accession"])
    return len(matched)


def snapshot_coverage(*, as_of, snapshots, coverage, registry, statements=(), sec=(), archive=()):
    """Aggregate dated evidence from decoded snapshots. No history is constructed.

    Counts describe this snapshot, not historical ingestion. Only parent rows
    enter the review funnel. Price basis and session flags are diagnostics,
    never proof of adjustment, exchange-calendar coverage or price eligibility.
    """
    if not day(as_of):
        raise ValueError("Expected an ISO calendar date")
    counts = dict.fromkeys(("invalid_rows", "invalid_previous", "conflicting_days", "listing_days",
        "duplicates", "parent_days", "previous_days", "retained", "zero_volume", "missing_volume",
        "cboe_alternate_book", "unknown_basis", "no_session_confirmation", "missing_availability",
        "identity_matches", "prior_identities", "candidate_listings", "candidate_issuers"), 0)
    registry = dict(_registry_matches(coverage, registry, as_of))
    counts["registry_matches"] = len(registry)
    counts["sec_publication_matches"] = _sec_receipts(sec, archive, as_of)
    statements = list(statements)
    totals = defaultdict(int)
    _statement_counts(statements, as_of, totals)
    for k in ("issuer_periods", "listing_references", "withheld_statements", "conflicting_periods",
              "unreviewed_periods", "unverified_consolidation"):
        counts[k] = totals[k]

    by_day, candidates = {}, set()
    for key, stamp, (_, mic, isin, currency, _) in _snapshot_days(snapshots, as_of, counts):
        r = registry.get(key)
        if not r or (mic, isin, currency) != (r["registryMic"], r["isin"], r["currency"]):
            continue
        counts["identity_matches"] += 1
        if r["checkedAt"] >= stamp:
            continue
        counts["prior_identities"] += 1
        # Re-evaluate the latest available vintage before each close day.
        # An amendment that arrived later cannot alter an earlier comparison.
        if stamp not in by_day:
            prior = (date.fromisoformat(stamp) - timedelta(days=1)).isoformat()
            by_day[stamp] = defaultdict(set)
            _statement_counts(statements, prior, defaultdict(int), by_day[stamp])
        if by_day[stamp][key] == {r["lei"]}:
            candidates.add((key, r["lei"]))
    counts["candidate_listings"] = len(candidates)
    counts["candidate_issuers"] = len({lei for _, lei in candidates})
    return counts


# Public ESEF projection contains undimensioned currency facts only.
_ESEF_TAGS = frozenset((
    "revenue", "revenueFromContracts", "insuranceRevenue", "operatingIncome",
    "netIncome", "parentNetIncome", "assets", "liabilities", "equity",
    "parentEquity", "cash", "operatingCashFlow", "ppePurchases",
))


def _annual_receipts(row, cutoff):
    lei, start, end = (row.get(k) for k in ("issuerLei", "periodStart", "periodEnd"))
    filings, listings = row.get("filings"), row.get("listingIds")
    if not (_lei(lei) and lei.isascii() and int("".join(str(int(c, 36)) for c in lei)) % 97 == 1
            and day(start) and day(end) and end <= cutoff
            and 350 <= (date.fromisoformat(end) - date.fromisoformat(start)).days + 1 <= 380
            and isinstance(listings, list) and listings and all(map(_text, listings))
            and isinstance(filings, list) and filings):
        return None
    prefix = f"https://filings.xbrl.org/filing/{lei}-{end}-ESEF-"
    receipts = {}
    for item in filings:
        if not isinstance(item, dict):
            return None
        url, published, available = (item.get(k) for k in ("url", "published", "available"))
        if not (_text(url) and re.fullmatch(re.escape(prefix) + r"[A-Z]{2}-[0-9]+", url)
                and day(published) and day(available) and end <= published <= available <= cutoff):
            return None
        if url in receipts and receipts[url] != (published, available):
            return None
        receipts[url] = published, available
    return receipts


def _annual_facts(row):
    metrics, currency = row.get("metrics"), row.get("currency")
    if not (_text(currency) and re.fullmatch("[A-Z]{3}", currency)
            and row.get("unit", currency) == currency and type(row.get("scale", 0)) is int
            and row.get("scale", 0) == 0 and not any(item.get(k) for item in [row, *row["filings"]]
                                               for k in ("dimensions", "segment", "segments"))
            and all(item.get(flag, False) is False for item in [row, *row["filings"]]
                    for flag in ("amended", "restated", "withdrawn"))
            and isinstance(metrics, dict) and metrics.keys() <= _ESEF_TAGS
            and {"assets", "equity"} <= metrics.keys()
            and {"netIncome", "parentNetIncome"} & metrics.keys()):
        return None
    facts = {}
    for tag, value in metrics.items():
        if not (_number(value) and len(str(value)) <= 80
                and re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?", str(value))):
            return None
        number = Decimal(str(value))
        if number.copy_abs() > Decimal("1e18"):
            return None
        facts[tag] = number
    return currency, facts


def esef_history_coverage(*, as_of, statements):
    """Count dated issuer periods and adjacent IFRS tags, without inferring growth.

    Dated coverage is distinct from reviewed comparability. The public input
    may contain agreed facts from multiple receipts for the same period.
    """
    if not day(as_of):
        raise ValueError("Expected an ISO calendar date")
    counts = dict.fromkeys((
        "withheld_rows", "conflicting_periods", "issuer_periods", "issuers",
        "filing_receipts", "listing_references", "reported_facts", "revised_periods",
        "unreviewed_periods", "unverified_consolidation", "adjacent_period_pairs",
        "shared_tags", "currency_changes", "gaps", "reviewed_pairs",
    ), 0)
    claims = defaultdict(set)
    history = defaultdict(list)
    for row in statements:
        proof = _annual_receipts(row, as_of) if isinstance(row, dict) else None
        if not proof:
            counts["withheld_rows"] += 1
            continue
        lei = row["issuerLei"]
        for listing in row["listingIds"]:
            claims[listing].add(lei)
        history[lei, row["periodEnd"]].append((_annual_facts(row), row, proof))

    annual = defaultdict(list)
    for (lei, end), versions in sorted(history.items()):
        first, original, _ = versions[0]
        start = original["periodStart"]
        listings = {key for _, row, _ in versions for key in row["listingIds"]}
        receipts = defaultdict(set)
        for _, _, sources in versions:
            for url, dates in sources.items():
                receipts[url].add(dates)
        invalid = sum(facts is None for facts, _, _ in versions)
        counts["withheld_rows"] += invalid
        if invalid == len(versions):
            continue
        if (invalid or any(facts != first or row["periodStart"] != start
                                 for facts, row, _ in versions)
                or any(claims[key] != {lei} for key in listings)
                or any(len(dates) != 1 for dates in receipts.values())):
            counts["conflicting_periods"] += 1
            continue
        currency, facts = first
        counts["issuer_periods"] += 1
        counts["filing_receipts"] += len(receipts)
        counts["listing_references"] += len(listings)
        counts["reported_facts"] += len(facts)
        counts["revised_periods"] += int(len(receipts) > 1)
        reviewed = all(r.get("identityMatch") == "reviewed" for _, r, _ in versions)
        group = all(r.get("consolidationVerified") is True for _, r, _ in versions)
        counts["unreviewed_periods"] += int(not reviewed)
        counts["unverified_consolidation"] += int(not group)
        annual[lei].append((date.fromisoformat(start), date.fromisoformat(end), currency,
                            set(facts), reviewed and group and len(receipts) == 1))

    counts["issuers"] = len(annual)
    for periods in annual.values():
        for previous, current in zip(periods, periods[1:]):
            if current[0] - previous[1] != timedelta(days=1):
                counts["gaps"] += 1
            elif previous[2] != current[2]:
                counts["currency_changes"] += 1
            else:
                counts["adjacent_period_pairs"] += 1
                counts["shared_tags"] += len(previous[3] & current[3])
                counts["reviewed_pairs"] += int(previous[4] and current[4])
    return counts


def _dk_availability_row(row, cutoff, registry):
    """Validate an availability-only Danish ESEF statement. Never synthesize publication."""
    from exchange_identity import valid_isin
    from gleif_isin_lei import valid_lei

    lei, start, end = row["issuerLei"], row["periodStart"], row["periodEnd"]
    ids, filings = row["listingIds"], row["filings"]
    if (row.keys() != {"issuerLei", "listingIds", "periodStart", "periodEnd", "filings",
                      "currency", "metrics", "identityMatch", "consolidationVerified"}
            or not _lei(lei) or not valid_lei(lei)
            or row["identityMatch"] != "exact_isin_mic_figi_to_lei_unreviewed"
            or row["consolidationVerified"] is not False
            or not isinstance(ids, list) or not ids or len(set(ids)) != len(ids)
            or not day(start) or not day(end) or end > cutoff
            or not 350 <= (date.fromisoformat(end) - date.fromisoformat(start)).days + 1 <= 380
            or not isinstance(filings, list) or not filings):
        return None
    for key in ids:
        ref = registry.get(key)
        if (not ref or ref["lei"] != lei or ref["registryMic"] != "XCSE"
                or key != "registry:XCSE:" + ref["figi"] or not valid_isin(ref["isin"])
                or any(ref.get(k, False) is not False for k in ("held", "revoked", "withdrawn"))):
            return None

    prefix = f"https://filings.xbrl.org/filing/{lei}-{end}-ESEF-DK-"
    receipts = {}
    for f in filings:
        if (not isinstance(f, dict) or f.keys() != {"url", "published", "available"}
                or f["published"] is not None or not _text(f["url"])
                or not re.fullmatch(re.escape(prefix) + r"(?:0|[1-9][0-9]{0,3})", f["url"])
                or not day(f["available"]) or not end <= f["available"] <= cutoff
                or f["url"] in receipts):
            return None
        receipts[f["url"]] = f["available"]
    checked = _annual_facts(row)
    if (not checked or checked[0] not in _ANNUAL_CURRENCIES or checked[1]["assets"] <= 0
            or any(not isinstance(v, str) or not re.fullmatch(r"-?[0-9]{1,19}(?:\.[0-9]{1,12})?", v)
                   for v in row["metrics"].values())):
        return None
    return start, tuple(sorted(ids)), checked, receipts


def review_danish_availability(*, as_of, statements, coverage, registry):
    """Private, undated-publication evidence. Excluded from history, publication and trading."""
    from decimal import localcontext

    if not day(as_of):
        raise ValueError("Expected an ISO calendar date")
    matched = dict(_registry_matches(coverage, registry, as_of))
    claims, versions = defaultdict(set), defaultdict(list)
    candidates = set()
    for row in statements:
        if not isinstance(row, dict):
            continue
        lei, end = row.get("issuerLei"), row.get("periodEnd")
        ids = row.get("listingIds")
        if isinstance(ids, list):
            for key in ids:
                if _text(key):
                    claims[key].add(lei if _text(lei) else None)
        if not _text(lei) or not _text(end):
            continue
        versions[lei, end].append(row)
        if (isinstance(ids, list) and any(_text(k) and k.startswith("registry:XCSE:") for k in ids)
                and isinstance(row.get("filings"), list)
                and any(isinstance(f, dict) and f.get("published") is None for f in row["filings"])):
            candidates.add((lei, end))

    results, held = [], []
    for lei, end in sorted(candidates):
        if any(k not in matched for r in versions[lei, end] if isinstance(r.get("listingIds"), list)
               for k in r["listingIds"] if _text(k)):
            held.append(dict(issuerLei=lei, periodEnd=end, reason="no_verified_listing_match"))
            continue
        try:
            parts = [_dk_availability_row(row, as_of, matched) for row in versions[lei, end]]
        except (KeyError, TypeError, ValueError, InvalidOperation, OverflowError):
            parts = [None]
        if None in parts:
            held.append(dict(issuerLei=lei, periodEnd=end, reason="unverified_evidence"))
            continue
        start, ids, (currency, amounts), _ = parts[0]
        receipts = {}
        conflict = any(claims[key] != {lei} for key in ids)
        for entry in parts:
            if entry[:3] != parts[0][:3]:
                conflict = True
            for url, available in entry[3].items():
                if receipts.setdefault(url, available) != available:
                    conflict = True
        sequence = sorted(receipts, key=lambda s: int(s.rsplit("-", 1)[1]))
        if conflict or any(not url.endswith(f"-{i}") for i, url in enumerate(sequence)) or (
                [receipts[url] for url in sequence] != sorted(receipts.values())):
            held.append(dict(issuerLei=lei, periodEnd=end, reason="conflicting_evidence"))
            continue
        with localcontext() as ctx:
            ctx.prec = 40
            residual = cash_gap = None
            if "liabilities" in amounts:
                residual = amounts["assets"] - amounts["equity"] - amounts["liabilities"]
            if {"netIncome", "operatingCashFlow"} <= amounts.keys():
                cash_gap = amounts["operatingCashFlow"] - amounts["netIncome"]
        results.append(dict(issuerLei=lei, listingIds=list(ids), periodStart=start, periodEnd=end,
                            currency=currency, published=None, available=max(receipts.values()),
                            receipts=[dict(url=url, available=receipts[url], published=None) for url in sequence],
                            identityReviewed=False, consolidationVerified=False,
                            reported={k: format(v, "f") for k, v in sorted(amounts.items())},
                            balance="missing_liabilities" if residual is None else "residual" if residual else "ties",
                            derived=dict(balanceResidual=None if residual is None else format(residual, "f"),
                                         operatingCashLessNetIncome=None if cash_gap is None else format(cash_gap, "f"))))
    counts = dict(issuers=len({r["issuerLei"] for r in results}), periods=len(results),
                  receipts=sum(len(r["receipts"]) for r in results),
                  facts=sum(len(r["reported"]) for r in results), heldPeriods=len(held))
    return dict(asOf=as_of, counts=counts, basis="repository_availability_only", privateReviewOnly=True,
                publicationEligible=False, backtestEligible=False, cases=results, held=held)


def _eu_dated_period(rows, cutoff):
    """Use only compatible, dated receipts for a single issuer-period."""
    receipts, anchor = {}, None
    for row in rows:
        sources = _annual_receipts(row, cutoff)
        if (not sources or len(sources) != len(row["filings"])
                or row.keys() != {"issuerLei", "listingIds", "periodStart", "periodEnd", "currency",
                                  "metrics", "filings", "consolidationVerified", "identityMatch"}
                or row["identityMatch"] != "exact_isin_mic_figi_to_lei_unreviewed"
                or row["consolidationVerified"] is not False
                or row["currency"] not in _ANNUAL_CURRENCIES
                or len(set(row["listingIds"])) != len(row["listingIds"])
                or any(f.keys() != {"url", "published", "available"} for f in row["filings"])):
            return None
        checked = _annual_facts(row)
        if (not checked or checked[1]["assets"] <= 0
                or any(not isinstance(v, str) or not re.fullmatch(r"-?[0-9]{1,19}(?:\.[0-9]{1,12})?", v)
                       for v in row["metrics"].values())):
            return None
        identity = row["periodStart"], sorted(row["listingIds"]), checked
        if anchor is not None and anchor != identity:
            return None
        anchor = identity
        for url, dates in sources.items():
            if receipts.setdefault(url, dates) != dates:
                return None

    # Dual-country filings have independent revision numbers.
    by_country = defaultdict(dict)
    for url, dates in receipts.items():
        _, country, revision = url.rsplit("-", 2)
        if not re.fullmatch(r"0|[1-9][0-9]{0,3}", revision):
            return None
        by_country[country][int(revision)] = dates
    for versions in by_country.values():
        if sorted(versions) != list(range(len(versions))):
            return None
        for i in range(1, len(versions)):
            if any(old > new for old, new in zip(versions[i-1], versions[i])):
                return None
    return [dict(url=url, published=pub, available=avail) for url, (pub, avail) in sorted(receipts.items())]


def _eu_calculations(reported):
    """Review arithmetic only. A residual is not evidence of erroneous accounts."""
    from decimal import localcontext, ROUND_HALF_EVEN

    values = {k: Decimal(v) for k, v in reported.items()}
    derived, holds = {}, {}
    with localcontext() as ctx:
        ctx.prec = 80
        ctx.rounding = ROUND_HALF_EVEN
        if "liabilities" in values:
            residual = values["assets"] - values["liabilities"] - values["equity"]
            derived["balanceResidual"] = format(residual, "f")
            if residual:
                holds["balance"] = "residual"
        else:
            holds["balance"] = "missing_liabilities"
        if "netIncome" not in values:
            holds["operatingCashLessNetIncome"] = "missing_net_income"
        elif "operatingCashFlow" not in values:
            holds["operatingCashLessNetIncome"] = "missing_operating_cash_flow"
        else:
            derived["operatingCashLessNetIncome"] = format(values["operatingCashFlow"] - values["netIncome"], "f")
        revenue = values.get("revenue")
        if revenue is None:
            holds["operatingMarginPct"] = "missing_total_revenue"
        elif any(values.get(key, revenue) != revenue for key in ("revenueFromContracts", "insuranceRevenue")):
            holds["operatingMarginPct"] = "competing_revenue"
        elif revenue <= 0:
            holds["operatingMarginPct"] = "nonpositive_revenue"
        elif "operatingIncome" not in values:
            holds["operatingMarginPct"] = "missing_operating_income"
        else:
            margin = 100 * values["operatingIncome"] / revenue
            derived["operatingMarginPct"] = format(margin.quantize(Decimal("0.01")), "f")
    return derived, holds


def review_european_statements(*, as_of, statements, coverage, registry):
    """Private diagnostics on tagged lines, never verified consolidated results.

    The dated and availability-only lanes share neither publication dates nor
    eligibility. Do not use these diagnostics for growth, trading or publication.
    """
    statements, coverage, registry = list(statements), list(coverage), list(registry)
    known = defaultdict(set)
    for ref in registry:
        if (isinstance(ref, dict) and _text(ref.get('listingId')) and ref.get('status') == 'verified'
                and day(ref.get('checkedAt')) and ref['checkedAt'] <= as_of):
            known[ref['listingId']].add(ref.get('lei') if _text(ref.get('lei')) else None)
    dk = review_danish_availability(as_of=as_of, statements=statements, coverage=coverage, registry=registry)
    available = {(r["issuerLei"], r["periodEnd"]): r for r in dk["cases"]}
    held = list(dk["held"])
    blocked = {(r["issuerLei"], r["periodEnd"]) for r in held}
    versions, claims, listings = defaultdict(list), defaultdict(set), defaultdict(list)
    for item in coverage:
        if isinstance(item, dict) and _text(item.get("id")):
            listings[item["id"]].append(item.get("mic"))
    for row in statements:
        if not isinstance(row, dict):
            raise ValueError("Malformed statement")
        lei, end = row.get("issuerLei"), row.get("periodEnd")
        if not _text(lei) or not _text(end):
            raise ValueError("Missing issuer-period key")
        versions[lei, end].append(row)
        if isinstance(row.get("listingIds"), list):
            for key in row["listingIds"]:
                if _text(key):
                    claims[key].add(lei)
    cases = []
    for key, rows in sorted(versions.items()):
        if key in blocked:
            continue
        lei, end = key
        row = rows[0]
        ids = row.get("listingIds")
        if (not isinstance(ids, list) or not ids
                or any(not _text(k) or not re.fullmatch(r"(?:ref|registry):[A-Z0-9]{4}:[^:\s]+", k)
                       or listings[k] != [k.split(":")[1]] or claims[k] != {lei}
                       or (known[k] and known[k] != {lei}) for k in ids)):
            held.append(dict(issuerLei=lei, periodEnd=end, reason="listing_conflict"))
            continue
        if key in available:
            receipts = available[key]["receipts"]
        else:
            try:
                receipts = _eu_dated_period(rows, as_of)
            except (ValueError, KeyError, TypeError, InvalidOperation, OverflowError):
                receipts = None
        if not receipts:
            held.append(dict(issuerLei=lei, periodEnd=end, reason="unverified_or_conflicting_statement"))
            continue
        reported = dict(row["metrics"])
        derived, holds = _eu_calculations(reported)
        cases.append(dict(issuerLei=lei, listingIds=sorted(ids), periodStart=row["periodStart"],
                          periodEnd=end, currency=row["currency"], receipts=receipts,
                          basis="availability_only" if key in available else "dated",
                          available=max(r["available"] for r in receipts), reported=reported,
                          derived=derived, holds=holds, identityReviewed=False, consolidationVerified=False))
    counts = dict(issuers=len({r["issuerLei"] for r in cases}), periods=len(cases), heldPeriods=len(held),
                  dated=sum(r["basis"] == "dated" for r in cases),
                  availabilityOnly=sum(r["basis"] == "availability_only" for r in cases),
                  receipts=sum(len(r["receipts"]) for r in cases), facts=sum(len(r["reported"]) for r in cases),
                  balanceTies=sum("balance" not in r["holds"] for r in cases),
                  cashGaps=sum("operatingCashLessNetIncome" in r["derived"] for r in cases),
                  operatingMargins=sum("operatingMarginPct" in r["derived"] for r in cases))
    return dict(asOf=as_of, counts=counts, cases=cases, held=held,
                privateReviewOnly=True, publicationEligible=False, backtestEligible=False)


def _sec_stamp(value):
    from datetime import datetime
    if not isinstance(value, str) or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|\+00:00)", value):
        raise ValueError("Invalid SEC observation")
    return datetime.fromisoformat(value)


def _sec_periods(cik, records, observed):
    """Retain accession boundaries. A later filing can restate an older year."""
    versions = defaultdict(set)
    statements = defaultdict(set)
    revised = set()
    accessions = {}
    for key, row in records.items():
        form = row["form"]
        if form not in ("10-Q", "10-Q/A", "10-K", "20-F", "40-F", "10-K/A", "20-F/A", "40-F/A"):
            raise ValueError("Unsupported form")
        tag, acc, filed = row["tag"], row["accession"], row["filed"]
        start, end = row["start"], row["end"]
        if (not isinstance(acc, str) or not re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", acc)
                or not day(filed) or not day(end) or not end <= filed <= observed
                or row["sourceUrl"] != f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{acc}-index.htm"
                or accessions.setdefault(acc, (form, filed)) != (form, filed)):
            raise ValueError("Unverified filing")
        if form in ("10-Q", "10-Q/A"):
            continue
        if form.endswith("/A"):
            revised.add(end)
            continue
        if tag not in ("NetIncomeLoss", "Assets"):
            continue
        if (row["unit"] != "USD" or type(row["value"]) not in (int, float) or not _number(row["value"])
                or key != "|".join((tag, "USD", start or "", end, acc))):
            raise ValueError("Invalid SEC fact")
        if tag == "NetIncomeLoss":
            if not day(start) or start > end:
                raise ValueError("Invalid duration")
            if not 350 <= (date.fromisoformat(end) - date.fromisoformat(start)).days + 1 <= 380:
                continue
        elif start is not None:
            raise ValueError("Expected instant assets")
        versions[end, tag].add((start, row["value"]))
        statements[acc, end].add(tag)

    conflict = {end for (end, _), values in versions.items() if len(values) > 1}
    complete = defaultdict(list)
    periods = set()
    for (acc, end), tags in statements.items():
        if len(tags) != 2 or end in conflict or end in revised:
            continue
        start, _ = next(iter(versions[end, "NetIncomeLoss"]))
        complete[acc].append((date.fromisoformat(end), date.fromisoformat(start)))
        periods.add(end)
    pairs = set()
    for years in complete.values():
        years.sort()
        for (prior, _), (current, start) in zip(years, years[1:]):
            if start - prior == timedelta(days=1):
                pairs.add((prior, current))
    return dict(periods=len(periods), facts=2 * len(periods), pairs=len(pairs),
                conflicts=len(conflict), revised=len(revised),
                withheld=len(({end for end, _ in versions} | revised) - periods))


def sec_annual_coverage(*, as_of, index, documents):
    """Aggregate SEC comparisons observable by end of UTC day, never backdated.

    The retained shard has one observation time. Even a same-accession pair
    supplies no evidence of a separate local observation in the earlier year.
    Counts measure tagged disclosures, not economic comparability or growth.
    """
    if (not day(as_of) or not isinstance(index, dict) or type(index.get("schemaVersion")) is not int
            or index["schemaVersion"] != 1 or not isinstance(index.get("issuers"), dict)
            or not index["issuers"] or index.get("sourceUrl") !=
            "https://www.sec.gov/search-filings/edgar-application-programming-interfaces"):
        raise ValueError("Invalid SEC index")
    attempted = _sec_stamp(index["lastAttempt"])
    counts = dict.fromkeys(("issuers", "periods", "facts", "pairs", "issuers_with_pairs",
                            "withheld", "conflicts", "revised", "unavailable", "earlier_observations"), 0)
    claims = defaultdict(set)
    for cik, meta in index["issuers"].items():
        if isinstance(meta, dict) and isinstance(meta.get("listingIds"), list):
            for lid in meta["listingIds"]:
                if _text(lid):
                    claims[lid].add(cik)
    for cik, meta in index["issuers"].items():
        try:
            if (not isinstance(cik, str) or not re.fullmatch("[0-9]{10}", cik) or not int(cik)
                    or not isinstance(meta, dict) or meta["status"] != "ok"
                    or meta["path"] != f"data/sec-companyfacts/{cik}.json"):
                raise ValueError("Invalid issuer")
            ids = meta["listingIds"]
            if (not isinstance(ids, list) or not ids or any(not _text(k) or claims[k] != {cik} for k in ids)
                    or len(ids) != len(set(ids))):
                raise ValueError("Ambiguous issuer")
            doc = documents[cik]
            observed = _sec_stamp(meta["lastSuccess"])
            if (doc["cik"] != cik or doc["taxonomy"] != "us-gaap" or doc["lastSuccess"] != meta["lastSuccess"]
                    or observed > attempted or attempted.date().isoformat() > as_of
                    or not isinstance(doc["records"], dict) or type(meta["records"]) is not int
                    or not 0 < meta["records"] == len(doc["records"])):
                raise ValueError("Unverified shard")
            result = _sec_periods(cik, doc["records"], observed.date().isoformat())
        except (KeyError, TypeError, ValueError, OverflowError):
            counts["unavailable"] += 1
            continue
        counts["issuers"] += 1
        counts["issuers_with_pairs"] += int(result["pairs"] > 0)
        for k, n in result.items():
            counts[k] += n
    return counts


def build(root, db_path, reviewed=None, observed_at=None):
    root=Path(root).resolve();db_path=Path(db_path).resolve()
    if db_path==root or root in db_path.parents:raise ValueError("warehouse must remain outside repository")
    db_path.parent.mkdir(parents=True,exist_ok=True)
    stamp=observed_at or now()
    # Retain the transaction boundary and release the file handle on exit.
    with closing(sqlite3.connect(db_path)) as db, db:
        for p in ("0002_research_assets.sql","0003_financial_history.sql"):
            db.executescript((root/"database"/p).read_text(encoding="utf8"))
        raw=list(read(root,"data/fundamentals.json").get("companies",{}).items())
        for item in reviewed or []:
            if item.get("reviewed") is not True or item.get("internalRetentionPermitted") is not True or not https(item.get("rightsReference")):raise ValueError("new filing batch requires reviewed retention permission")
            raw.append((item.get("subject"),item.get("filing")))
        for subject,x in raw:
            f=filing(subject,x)
            if not f:continue
            fp=digest(f);k=(subject,f["asOf"],f["period"],f["currency"])
            prev=db.execute("SELECT fingerprint FROM financial_revision WHERE subject=? AND period_end=? AND period_label=? AND currency=? ORDER BY observed_at DESC,rowid DESC LIMIT 1",k).fetchone()
            db.execute("INSERT OR IGNORE INTO financial_revision VALUES (?,?,?,?,?,?,?,?,?,?)",(*k,fp,stamp,f["published"],f["sourceUrl"],canon(f),prev[0] if prev and prev[0]!=fp else None))
            for metric,value in f["metrics"].items():
                db.execute("INSERT OR IGNORE INTO filing_fact VALUES (?,?,?,?,?,?,?,?,?)",(subject,f["asOf"],f["period"],f["published"] or "unknown",f["currency"],metric,value,f["sourceUrl"],fp))
        for x in read(root,"data/issuer-identities.json").get("entities",[]):
            y=identity(x)
            if not y:continue
            t=y["ticker"];fp=digest(y);source=y.get("evidence") or y.get("corporateActionSource")
            prev=db.execute("SELECT fingerprint FROM identity_revision WHERE ticker=? ORDER BY observed_at DESC,rowid DESC LIMIT 1",(t,)).fetchone()
            db.execute("INSERT OR IGNORE INTO identity_revision VALUES (?,?,?,?,?,?)",(t,fp,stamp,source,canon(y),prev[0] if prev and prev[0]!=fp else None))
            action=y.get("corporateActionSource") or y.get("evidence")
            if (y.get("previousTicker") or y.get("previousIsin")) and y.get("historyPolicy") and https(action):
                db.execute("INSERT OR IGNORE INTO corporate_action_evidence VALUES (?,?,?,?,?,?,?,?)",(t,fp,y.get("previousTicker"),y.get("previousIsin"),y.get("isin"),y.get("effectiveDate"),y["historyPolicy"],action))
        for x in read(root,"data/events.json").get("items",[]):
            y=event(x)
            if y:db.execute("INSERT OR IGNORE INTO corporate_event_revision VALUES (?,?,?,?,?,?,?)",(y["ticker"],y["type"],y["date"],digest(y),stamp,y["sourceUrl"],canon(y)))
        return {t:db.execute("SELECT COUNT(*) FROM "+t).fetchone()[0] for t in ("financial_revision","filing_fact","identity_revision","corporate_action_evidence","corporate_event_revision")}


_ANNUAL_CURRENCIES = frozenset(("NOK", "SEK", "DKK", "EUR", "USD", "GBP", "CHF", "CAD"))


def review_annual_balance(*, as_of, document, facts):
    """Private offline review of one independently verified annual document.

    Facts are base-unit decimal strings. 'decimals' is explicit base-unit
    reporting precision (e.g. -3 for nearest thousand, 'INF' for exact).
    A balance compatible with rounding still needs review. Never plug a gap.
    """
    from decimal import localcontext
    from exchange_identity import valid_isin
    from gleif_isin_lei import valid_lei

    identity = {"listingId", "isin", "mic", "lei", "scope", "sha256"}
    fields = identity | {"url", "verified", "published", "observed", "currency",
                         "periodStart", "periodEnd", "kind"}
    if (not isinstance(document, dict) or document.keys() != fields
            or document["verified"] is not True or document["kind"] != "annual_report"
            or document["scope"] not in ("consolidated", "parent_only")
            or not _security(document) or not valid_isin(document["isin"])
            or not _lei(document["lei"]) or not valid_lei(document["lei"])
            or not _text(document["currency"]) or document["currency"] not in _ANNUAL_CURRENCIES
            or not _source(document["url"]) or re.search(r"[\s\\#\x00-\x1f]", document["url"])
            or not _text(document["sha256"]) or not re.fullmatch("[a-f0-9]{64}", document["sha256"])):
        raise ValueError("Unverified annual document")
    start, end = document["periodStart"], document["periodEnd"]
    published, observed = document["published"], document["observed"]
    if (not all(map(day, (as_of, start, end, published, observed)))
            or not end <= published <= observed <= as_of
            or not 350 <= (date.fromisoformat(end) - date.fromisoformat(start)).days + 1 <= 380):
        raise ValueError("Invalid annual dates")
    if not isinstance(facts, (list, tuple)) or len(facts) > 500:
        raise ValueError("Invalid fact batch")

    balance = {"assets", "liabilities", "equity"}
    required = balance | {"netIncome"}
    instant = balance | {"parentEquity", "cash"}
    fact_fields = identity | {"metric", "amount", "decimals", "unit", "scale", "start", "end", "locator"}
    amounts, precision, conflicts = {}, {}, set()
    # At most 19 integer and 12 fractional digits per input. Preserve the
    # smallest supported unit even when subtracting two very large totals.
    with localcontext() as ctx:
        ctx.prec = 48
        for row in facts:
            if not isinstance(row, dict) or row.keys() != fact_fields:
                raise ValueError("Unverified annual fact fields")
            tag, raw, decimals = row["metric"], row["amount"], row["decimals"]
            if (not _text(tag) or tag not in _ESEF_TAGS
                    or any(row[k] != document[k] for k in identity)
                    or row["start"] != (None if tag in instant else start) or row["end"] != end
                    or row["unit"] != document["currency"] or type(row["scale"]) is not int or row["scale"] != 0
                    or not _text(row["locator"]) or len(row["locator"]) > 240
                    or not _text(raw) or not re.fullmatch(r"-?[0-9]{1,19}(?:\.[0-9]{1,12})?", raw)
                    or not (decimals == "INF" or (type(decimals) is int and -9 <= decimals <= 12))):
                raise ValueError("Unverified annual fact")
            value = Decimal(raw)
            quantum = Decimal(0) if decimals == "INF" else Decimal(1).scaleb(-decimals)
            if value.copy_abs() > Decimal("1e18") or (quantum and value % quantum):
                raise ValueError("Amount contradicts stated precision")
            if tag in amounts and (amounts[tag] != value or precision[tag] != decimals):
                conflicts.add(tag)
            amounts.setdefault(tag, value)
            precision.setdefault(tag, decimals)

        # A conflicting tag has no safely selectable amount. Preserve all
        # supplied observations for review without promoting the first one.
        usable = amounts.keys() - conflicts
        missing = required - amounts.keys()
        delta = tolerance = None
        status = "unavailable"
        if balance <= usable:
            delta = amounts["assets"] - amounts["liabilities"] - amounts["equity"]
            tolerance = sum((Decimal(1).scaleb(-precision[k]) for k in balance
                             if precision[k] != "INF"), Decimal(0)) / 2
            status = ("exact" if delta == 0 else
                      "possible_rounding" if abs(delta) <= tolerance else "unresolved")
        holds = []
        if document["scope"] != "consolidated":
            holds.append("parent_only")
        if missing:
            holds.append("incomplete")
        if conflicts:
            holds.append("conflict")
        if status in ("possible_rounding", "unresolved"):
            holds.append(status)
        return dict(document=document.copy(), reviewRequired=True, publicPublication=False,
                    balanceStatus=status, difference=format(delta, "f") if delta is not None else None,
                    roundingBound=format(tolerance, "f") if tolerance is not None else None,
                    holds=holds, missing=sorted(missing), conflicts=sorted(conflicts),
                    observations=[row.copy() for row in facts],
                    metrics={tag: format(amounts[tag], "f") for tag in sorted(usable)})


def review_annual_documents(*, as_of, records):
    """Compare verified extracts privately. Never assemble a statement from fragments."""
    if not isinstance(records, (list, tuple)) or not 1 <= len(records) <= 32:
        raise ValueError("Expected one to 32 annual extracts")
    keys = ("listingId", "isin", "mic", "lei", "periodStart", "periodEnd", "scope", "currency")
    subject = None
    by_digest, by_metric = {}, {}
    holds = set()
    has_complete_extract = False
    for item in records:
        if not isinstance(item, dict) or item.keys() != {"document", "facts"}:
            raise ValueError("Expected original document and facts")
        checked = review_annual_balance(as_of=as_of, **item)
        doc = checked["document"]
        identity = {k: doc[k] for k in keys}
        if subject is None:
            subject = identity
        elif subject != identity:
            raise ValueError("Different issuer, listing, year, scope or currency")
        digest = doc["sha256"]
        source = by_digest.setdefault(digest, dict(links=set(), signatures=set(), holds=set()))
        source["links"].add((doc["url"], doc["published"], doc["observed"]))
        source["holds"].update(checked["holds"])
        holds.update(checked["holds"])
        if not checked["missing"]:
            has_complete_extract = True
        signature = set()
        for row in checked["observations"]:
            tag = row["metric"]
            # Precision is part of the claim. Never resolve a conflict by order.
            key = (Decimal(row["amount"]), row["decimals"])
            signature.add((tag, key))
            evidence = by_metric.setdefault(tag, {})
            refs = evidence.setdefault(key, set())
            refs.add((digest, doc["url"], row["locator"], row["amount"]))
        source["signatures"].add((doc["published"], frozenset(signature)))

    sources = []
    for digest, entry in sorted(by_digest.items()):
        if len(entry["signatures"]) > 1:
            entry["holds"].add("inconsistent_extract")
            holds.add("inconsistent_extract")
        sources.append(dict(sha256=digest, holds=sorted(entry["holds"]),
                            references=[dict(url=u, published=p, observed=o)
                                        for u, p, o in sorted(entry["links"])]))

    metrics = {}
    conflicts = []
    for tag, groups in sorted(by_metric.items()):
        variants = []
        for (_, decimals), refs in sorted(groups.items(), key=lambda v: (v[0][0], str(v[0][1]))):
            variants.append(dict(decimals=decimals, documents=len({ref[0] for ref in refs}),
                                 references=[dict(sha256=h, url=u, locator=loc, amount=value)
                                             for h, u, loc, value in sorted(refs)]))
        if len(variants) > 1:
            conflicts.append(tag)
            holds.add("conflict")
        metrics[tag] = dict(variants=variants)
    core = {"assets", "equity", "liabilities", "netIncome"}
    missing = core.difference(metrics)
    if not missing and not has_complete_extract:
        holds.add("split_statement")
    return dict(identity=subject, documentCount=len(sources), sources=sources,
                metrics=metrics, missing=sorted(missing), conflicts=conflicts,
                holds=sorted(holds), reviewRequired=True, publicPublication=False)


_INTAKE_METRICS = frozenset(("assets", "equity", "liabilities", "netIncome",
                             "cash", "revenue", "operatingCashFlow"))
_INTAKE_PIN = {"listingId", "isin", "mic", "lei", "verified", "periodStart", "periodEnd", "currency"}


def _annual_intake_record(as_of, pin, record):
    """Flat research rows describe observations only. Never infer proof from notes."""
    structured = "document" in record
    doc = record["document"] if structured else record
    actions, observed = set(), set()
    if not pin.get("listingId") or any(doc.get(k) != pin.get(k) for k in ("listingId", "isin", "mic", "lei")):
        actions.add("verify_primary_security")
    if doc.get("scope") != "consolidated":
        actions.add("verify_scope")
    if not pin.get("periodEnd") or any(doc.get(k) != pin.get(k) for k in ("periodStart", "periodEnd")):
        actions.add("verify_period")
    if not pin.get("currency") or doc.get("currency") != pin.get("currency"):
        actions.add("verify_units")
    if (doc.get("verified") is not True or doc.get("kind") != "annual_report"
            or not _source(doc.get("url")) or not _text(doc.get("sha256"))
            or not re.fullmatch("[a-f0-9]{64}", doc["sha256"])
            or not day(doc.get("published")) or not day(doc.get("observed"))
            or not doc["published"] <= doc["observed"] <= as_of
            or (pin.get("periodEnd") and pin["periodEnd"] > doc["published"])):
        actions.add("verify_source")

    if not structured:
        aliases = {"profit": "netIncome", "cfo": "operatingCashFlow"}
        for k, amount in record.items():
            tag = aliases.get(k, k)
            if tag in _INTAKE_METRICS and amount is not None and amount != "":
                observed.add(tag)
        actions.add("provide_verified_extract")
        if observed:
            actions.update(("verify_units", "verify_precision", "locate_facts"))
        return observed, actions

    rows = record.get("facts")
    if record.keys() != {"document", "facts"} or not isinstance(rows, (list, tuple)) or len(rows) > 500:
        raise ValueError("Invalid extract envelope")
    for row in rows:
        if not isinstance(row, dict) or not _text(row.get("metric")):
            raise ValueError("Missing fact identifier")
        tag = row["metric"]
        if tag in _INTAKE_METRICS and row.get("amount") not in (None, ""):
            observed.add(tag)
        if any(row.get(k) != doc.get(k) for k in ("listingId", "isin", "lei", "mic", "sha256")):
            actions.add("verify_fact_identity")
        instant = tag in ("assets", "equity", "liabilities", "cash", "parentEquity")
        if (row.get("end") != doc.get("periodEnd")
                or row.get("start") != (None if instant else doc.get("periodStart"))):
            actions.add("verify_period")
        if not _text(row.get("amount")) or not _number(row["amount"]):
            actions.add("verify_amount")
        if row.get("scope") != "consolidated":
            actions.add("verify_scope")
        if not _text(row.get("locator")):
            actions.add("locate_facts")
        if row.get("unit") != pin.get("currency") or type(row.get("scale")) is not int or row["scale"] != 0:
            actions.add("verify_units")
        precision = row.get("decimals")
        if precision != "INF" and not (type(precision) is int and -9 <= precision <= 12):
            actions.add("verify_precision")
    if not actions:
        try:
            # DATA31 checks exact fields, including identity, locator, dimensions,
            # dates, amount and precision on every line before DATA34 sees it.
            review_annual_balance(as_of=as_of, **record)
        except ValueError:
            actions.add("verify_document_and_fact_proof")
    return observed, actions


def audit_annual_intake(*, as_of, roster, records):
    """Private, offline audit. Supply independently checked primary securities and fiscal years.

    A minimal ISIN / MIC / LEI roster routes observations only. An independently
    verified pin and one consolidated statement must themselves
    carry all seven values to count as complete. Ambiguous evidence holds the
    case for review. No figures are returned from unverified research rows.
    """
    from exchange_identity import valid_isin
    from gleif_isin_lei import valid_lei

    if (not day(as_of) or not isinstance(roster, (list, tuple)) or not 1 <= len(roster) <= 500
            or not isinstance(records, (list, tuple)) or len(records) > 32*len(roster)):
        raise ValueError("Invalid intake batch")
    pins, listings, issuers = {}, set(), set()
    for pin in roster:
        if (not isinstance(pin, dict) or not _isin(pin.get("isin")) or not valid_isin(pin["isin"])
                or not _lei(pin.get("lei")) or not valid_lei(pin["lei"])
                or not _text(pin.get("mic")) or not re.fullmatch(r"[A-Z0-9]{4}", pin["mic"])
                or pin["isin"] in pins or pin["lei"] in issuers):
            raise ValueError("Invalid or ambiguous annual roster")
        if pin.keys() != {"isin", "mic", "lei"} and (
                pin.keys() != _INTAKE_PIN or not _security(pin) or pin["listingId"] in listings
                or pin["currency"] not in _ANNUAL_CURRENCIES
                or not day(pin["periodStart"]) or not day(pin["periodEnd"]) or pin["periodEnd"] > as_of
                or not 350 <= (date.fromisoformat(pin["periodEnd"]) -
                               date.fromisoformat(pin["periodStart"])).days + 1 <= 380):
            raise ValueError("Invalid or ambiguous annual roster")
        pins[pin["isin"]] = pin
        listings.add(pin.get("listingId"))
        issuers.add(pin["lei"])

    batches, owners = defaultdict(list), {}
    for record in records:
        doc = record.get("document", record) if isinstance(record, dict) else None
        if not isinstance(doc, dict) or not _isin(doc.get("isin")) or doc["isin"] not in pins:
            raise ValueError("Unmatched issuer evidence")
        digest = doc.get("sha256")
        if _text(digest) and owners.setdefault(digest, doc["isin"]) != doc["isin"]:
            raise ValueError("Statement digest linked to multiple issuers")
        batch = batches[doc["isin"]]
        if len(batch) >= 32:
            raise ValueError("Too many issuer records")
        batch.append(record)

    cases = []
    for isin, pin in sorted(pins.items()):
        observed, actions, validated = set(), set(), []
        statement_tags = []
        if not batches[isin]:
            actions.add("obtain_annual_statement")
        if pin.get("verified") is not True:
            actions.add("verify_roster")
        for record in batches[isin]:
            tags, problems = _annual_intake_record(as_of, pin, record)
            observed.update(tags)
            actions.update(problems)
            if not problems and pin.get("verified") is True:
                validated.append(record)
                statement_tags.append(tags)
        review = review_annual_documents(as_of=as_of, records=validated) if validated else None
        if review:
            actions.update(review["holds"])
        eligible = set()
        if review and not actions:
            verified = _INTAKE_METRICS.intersection(review["metrics"])
            if verified in statement_tags:
                eligible = verified
            else:
                actions.add("verify_single_statement")
        missing = _INTAKE_METRICS - observed
        if observed and missing:
            actions.add("obtain_missing_lines")
        cases.append(dict(isin=isin, observed=sorted(observed), eligible=sorted(eligible),
                          held=sorted(observed - eligible), missing=sorted(missing),
                          complete=eligible == _INTAKE_METRICS, actions=sorted(actions),
                          reconciliation=review))
    return dict(reviewRequired=True, publicPublication=False, issuers=cases,
                complete=sum(c["complete"] for c in cases))


def _statement_locator(value):
    """Reject missing-reference markers even when padded with punctuation."""
    if not _text(value) or len(value) > 240 or not value.isprintable():
        return False
    token = "".join(ch for ch in value.casefold() if ch.isalnum())
    return len(token) >= 2 and token not in {
        "na", "nil", "none", "null", "unknown", "undefined", "unavailable",
        "notavailable", "notapplicable", "notreported", "notprovided", "missing",
        "pending", "placeholder", "tba", "tbc", "tbd", "todo",
    }


def review_reported_lines(*, as_of, pin, document, stored, lines):
    """Privately reconcile one reviewed annual extract to an independent base-unit record.

    'reported' is normalized signed decimal text, not an archival transcription.
    'scale' is the stated power of ten and 'decimals' the declared base-unit
    precision. Both must be supplied. Never guess either from the stored amount.
    Pass only reviewed group totals. Leave unsupported lines out of the extract.
    """
    from decimal import localcontext

    audit_annual_intake(as_of=as_of, roster=[pin], records=[])
    review_annual_balance(as_of=as_of, document=document, facts=[])
    if (pin.get("verified") is not True or document["scope"] != "consolidated"
            or any(pin.get(field) != document[field] for field in _INTAKE_PIN)):
        raise ValueError("Unverified statement roster or scope")
    bound = {"isin", "periodStart", "periodEnd", "currency", "sha256", "url", "published"}
    if (not isinstance(stored, dict) or stored.keys() != bound | {"amounts"}
            or any(stored[k] != document[k] for k in bound)
            or not isinstance(stored["amounts"], dict)
            or not stored["amounts"].keys() <= _INTAKE_METRICS):
        raise ValueError("Different or unverified retained document")

    expected = {}
    for tag, raw in stored["amounts"].items():
        if raw is None:
            continue
        if not _text(raw) or not re.fullmatch(r"-?[0-9]{1,19}(?:\.[0-9]{1,12})?", raw):
            raise ValueError("Expected a retained base-unit decimal string")
        expected[tag] = Decimal(raw)

    if not isinstance(lines, (list, tuple)) or not 1 <= len(lines) <= 500:
        raise ValueError("Expected one to 500 reviewed statement lines")
    identity = {"listingId", "isin", "mic", "lei", "scope", "sha256"}
    fields = identity | {"metric", "unit", "reported", "scale", "decimals", "start",
                         "end", "locator", "basis", "verified"}
    facts, locators = [], {}
    with localcontext() as ctx:
        ctx.prec = 48
        for line in lines:
            if (not isinstance(line, dict) or line.keys() != fields
                    or line["verified"] is not True or line["basis"] != "reported_total"
                    or any(line[k] != document[k] for k in identity)
                    or line["unit"] != document["currency"]
                    or not _statement_locator(line["locator"])):
                raise ValueError("Unverified or ambiguous annual statement line")
            tag = line["metric"]
            start = document["periodStart"] if tag in ("revenue", "netIncome", "operatingCashFlow") else None
            if (not _text(tag) or tag not in expected or line["start"] != start
                    or line["end"] != document["periodEnd"]
                    or locators.setdefault(line["locator"], tag) != tag):
                raise ValueError("Check retained metric, reporting period and locator")
            raw, scale, decimals = line["reported"], line["scale"], line["decimals"]
            if (not _text(raw) or not re.fullmatch(r"-?[0-9]{1,19}(?:\.[0-9]{1,12})?", raw)
                    or type(scale) is not int or scale not in (0, 3, 6, 9)
                    or type(decimals) is not int or len(raw.partition(".")[2]) != decimals + scale):
                raise ValueError("Check the explicit reporting scale and precision")
            amount = Decimal(raw) * (10 ** scale)
            if amount != expected[tag]:
                raise ValueError("Reported and retained amounts differ")
            fact = {k:v for k, v in line.items() if k not in ("basis", "reported", "verified")}
            facts.append(dict(fact, amount=format(amount, "f"), scale=0))

    result = audit_annual_intake(as_of=as_of, roster=[pin],
                                 records=[dict(document=document, facts=facts)])
    case = result["issuers"][0]
    case["storedWithoutProof"] = sorted(expected.keys() - set(case["observed"]))
    return result


def _tracked_line_review(row, pin, proofs, sources, as_of):
    """Cross-check independently reviewed group evidence, never synthesize it."""
    from urllib.parse import urlsplit

    if not proofs:
        return "need_statement_proof"
    if len(proofs) != 1:
        return "ambiguous_proof"
    proof, = proofs
    try:
        doc = proof["document"]
        url = urlsplit(doc["url"])
        if (proof.keys() != {"pin", "document", "stored", "lines"} or proof["pin"] != pin
                or doc["published"] != row["receipts"][0]["published"]
                or url.scheme != "https" or url.username is not None or not url.hostname
                or url.port not in (None, 443) or not url.path.strip("/")
                or url.hostname.rstrip(".").split(".")[-3:] == ["filings", "xbrl", "org"]
                or sources[doc["url"]] != 1 or sources[doc["sha256"]] != 1):
            return "verify_source_or_identity"
        result = review_reported_lines(as_of=as_of, **proof)["issuers"][0]
        if not result["complete"]:
            return "incomplete_or_conflicting_proof"
        for tag in _INTAKE_METRICS:
            if Decimal(proof["stored"]["amounts"][tag]) != Decimal(row["reported"][tag]):
                return "different_reported_amount"
    except (KeyError, TypeError, ValueError, AttributeError, InvalidOperation):
        return "invalid_statement_proof"
    return "matched_for_review"


def review_tracked_statements(*, as_of, statements, coverage, registry, directory, proofs=()):
    """Join DATA39 to operator-reviewed DATA36 inputs privately, without contacting sources.

    Supply independent, verified annual extracts and retained base-unit observations
    as review_reported_lines arguments, never from the tagged values being checked.
    A match is a research comparison only. No amounts or untrusted URLs are exported.
    """
    from collections import Counter
    from exchange_identity import valid_isin
    from gleif_isin_lei import valid_lei

    coverage, registry = list(coverage), list(registry)
    review = review_european_statements(as_of=as_of, statements=statements,
                                         coverage=coverage, registry=registry)
    matches = dict(_registry_matches(coverage, registry, as_of))
    owners, primary, grouped = defaultdict(list), defaultdict(list), defaultdict(list)
    for company in directory:
        if not isinstance(company, dict) or not isinstance(company.get("listingIds"), list):
            raise ValueError("Invalid company directory")
        for key in company["listingIds"]:
            owners[key].append(company)
        primary[company.get("id")].append(company)
    sources = Counter()
    for proof in proofs:
        if not isinstance(proof, dict) or not isinstance(proof.get("pin"), dict):
            raise ValueError("Missing independent statement pin")
        pin = proof["pin"]
        key = pin.get("lei"), pin.get("periodEnd")
        if not _text(key[0]) or not day(key[1]):
            raise ValueError("Unknown statement proof target")
        grouped[key].append(proof)
        doc = proof.get("document")
        if isinstance(doc, dict):
            sources.update(doc.get(k) for k in ("url", "sha256") if _text(doc.get(k)))

    cases = [dict(r, listingId=None) for r in review["held"]]
    for row in review["cases"]:
        lei, end, ids = row["issuerLei"], row["periodEnd"], row["listingIds"]
        missing = sorted(_INTAKE_METRICS - row["reported"].keys())
        key = None
        if missing:
            reason = "missing_reported_lines"
        elif "balance" in row["holds"]:
            reason = "verify_balance"
        elif row["basis"] != "dated":
            reason = "need_publication_date"
        elif len(row["receipts"]) != 1:
            reason = "resolve_filing_versions"
        else:
            reason = "verify_primary_identity"
            candidates = [k for k in ids if primary[k]]
            if len(candidates) == 1:
                listing, = candidates
                ref = matches.get(listing)
                company = primary[listing][0]
                if (ref and len(primary[listing]) == 1 and company.get("kind") == "listed"
                        and all(owners[k] == [company] for k in ids)
                        and company.get("isin") == ref["isin"] and valid_isin(ref["isin"])
                        and company.get("mic") == ref["registryMic"]
                        and ref["lei"] == lei and valid_lei(lei)
                        and (not listing.startswith("registry:") or listing.endswith(":" + ref["figi"]))):
                    key = listing
                    pin = dict(listingId=key, isin=ref["isin"], mic=ref["registryMic"], lei=lei,
                               periodStart=row["periodStart"], periodEnd=end,
                               currency=row["currency"], verified=True)
                    reason = _tracked_line_review(row, pin, grouped[lei, end], sources, as_of)
        cases.append(dict(issuerLei=lei, periodEnd=end, listingId=key,
                          reason=reason, missing=missing))
    known = {(r["issuerLei"], r["periodEnd"]) for r in cases}
    if grouped.keys() - known:
        raise ValueError("Unmatched statement proof")
    # Prioritize fully identified cases, then first resolve identity and
    # filing conflicts before seeking additional lines. No amounts drive rank.
    def priority(case):
        if case["reason"] == "matched_for_review":
            return 0
        if case["listingId"]:
            return 1 if case["reason"] == "need_statement_proof" else 2
        return 4 if case.get("missing") else 3

    cases.sort(key=lambda r: (priority(r), len(r.get("missing", [])), r["issuerLei"], r["periodEnd"]))
    return dict(asOf=as_of, cases=cases, counts=dict(Counter(r["reason"] for r in cases)),
                privateReviewOnly=True, publicationEligible=False, backtestEligible=False)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--private-db",required=True);p.add_argument("--reviewed-filings")
    a=p.parse_args();batch=json.loads(Path(a.reviewed_filings).read_text(encoding="utf8")) if a.reviewed_filings else []
    print("PRIVATE_FINANCIAL_HISTORY "+json.dumps(build(ROOT,a.private_db,batch),sort_keys=True))
if __name__=="__main__":main()
