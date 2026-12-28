"""V54: append source-linked financial/identity revisions to the V46 private warehouse.

No network requests, inferred split adjustments, unlicensed equity bars or public data export.
Only existing repository reference/filing/event inputs and optional operator-reviewed filing batches.
"""
from __future__ import annotations
import argparse,json,sqlite3
import re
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


def _statement_counts(rows, cutoff, counts):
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
        if row.get("identityMatch") == "reviewed":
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
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--private-db",required=True);p.add_argument("--reviewed-filings")
    a=p.parse_args();batch=json.loads(Path(a.reviewed_filings).read_text(encoding="utf8")) if a.reviewed_filings else []
    print("PRIVATE_FINANCIAL_HISTORY "+json.dumps(build(ROOT,a.private_db,batch),sort_keys=True))
if __name__=="__main__":main()
