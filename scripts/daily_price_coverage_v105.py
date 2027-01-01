"""V105: source-dated daily coverage and missing-price recovery audit for all listing IDs.

Reads existing published scanner / inventory metadata only. Never fetches quotes,
claims exchange-close certification, copies vendor bars, overwrites the scanner,
or assumes that a dated A/B pair observation is a daily market quote.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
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
    if version != price_health.get("calendarVersion") or (not venue_check and "venueCalendar" in signals):
        raise ValueError("Unsupported or inconsistent venue calendar")
    calendar = freshness.snapshot_calendar(signals) if venue_check else False
    if (calendar or None) != version:
        raise ValueError("Ambiguous venue calendar")
    target = coverage_date(signals, scan_timestamp) if venue_check else comparison_date(scan_timestamp)

    def quality_for(row):
        if not venue_check:
            return price_quality(row, target)
        return completed_quality(row,target,scan_timestamp,calendar=calendar)

    method = (f"Venue majority at scan time with limited {freshness.calendar_span(calendar)} cash market exceptions" if version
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


# Reuse the same signed-directory checks, input order and share-class rules as
# the public price scope. The scan already runs Node for the inventory build.
_DIRECTORY_JS = """
import {readFileSync} from 'node:fs';
import {universe} from './sw2/common-v2.js';
import sourceQueue from './scripts/price_source_queue.cjs';
import {priceFiles,priceScope} from './sw2/stockwatch-v2.js';
const d = Object.fromEntries(Object.entries(priceFiles).map(([k,path]) =>
    [k, JSON.parse(readFileSync(path, 'utf8'))]));
const a = priceScope(d);
if (!a || d.context.generated !== a.scannedAt) throw Error('Inconsistent directory snapshot');
// A successful retrieval can mix several trade dates. Use the selected
// observation's date, never the file generation, receipt or batch session.
const sourceDates = {};
const sessions = process.argv[1]==='review-sessions' ? [] : null;
// Use the same retirement and venue policy as the legacy queue, without
// treating its missing-price population as the full post-fallback gap.
const policy=sourceQueue.build(d.listing);
const excluded=new Map(policy.excludedListings.map(x=>[x.id,x]));
const gaps=new Set(a.missing.map(x=>x.id));
const withoutClass=new Set(a.noPricedClass);
const baseline=new Map(d.listing.records.map(x=>[x.id,x]));
const inputs=new Map([...d.listing.records,...d.grid.records].map(x=>[x.id,x]));
const watch=new Map(d.watch.tickers.map(x=>[x.ticker,x]));
const scan=new Map(d.signals.companies.map(x=>[x.ticker,x]));
const recovery={missing:[],excluded:[],retained:[],scannerFallbacks:[],
    history:{connected:[],missing:[],unknown:[]}};
let intradaySelected = 0;
for (const row of universe(d)) {
    const quote = row.c || row.ms;
    const id=row.id, issuer=row.issuer.id, mic=row.mic, scanned=scan.has(id);
    if(typeof id!=='string'||!id.trim()||typeof issuer!=='string'||!issuer.trim()||
        typeof mic!=='string'||!/^[A-Z0-9]{4}$/.test(mic))throw Error('Missing listing identity');
    for(const field of ['mic','isin']){
        const values=[row,inputs.get(id),watch.get(id),scan.get(id)].map(r=>r?.[field]).filter(Boolean);
        if(new Set(values).size>1)throw Error('Conflicting listing identity');
    }
    const history=baseline.get(id)?.licensedHistory;
    recovery.history[history===true?'connected':history===false?'missing':'unknown'].push(id);
    if(excluded.has(id)&&!gaps.has(id))throw Error('Retired listing has a current price');
    if(gaps.has(id)){
        const gap={id,issuer,mic,scanned,otherClassPriced:!withoutClass.has(issuer)};
        if(excluded.has(id)){
            recovery.excluded.push({...gap,...excluded.get(id)});
        }else{
            const group=Object.values(policy.queues).find(q=>q.venues.includes(row.venue))||policy.queues.other;
            const next=!sourceQueue.validISIN(row.isin)?'verify_listing_identity':
                group===policy.queues.other?'review_venue_source':'review_mapping_and_rights';
            const evidence=[inputs.get(id),watch.get(id),scan.get(id)].filter(Boolean);
            const values=k=>new Set(evidence.map(r=>r[k]).filter(Boolean));
            const hint=inputs.get(id)?.name?.match(/-([AB])$/)?.[1];
            const classes=values('shareClass');
            if(hint)classes.add(hint);
            recovery.missing.push({...gap,venueStatus:group.status,next,
                figi:row.figi||null,isin:row.isin||null,
                classHint:[...classes][0]||null,multipleListings:row.issuer.listingIds.length>1,
                conflict:classes.size>1 || values('figi').size>1,
                observedAt:a.scannedAt});
        }
        continue;
    }
    if (row.c && row.c.sessionComplete === false) intradaySelected++;
    const source = row.c ? 'Scan' : quote.src || 'Other end-of-day';
    const observation={id,issuer,date:quote.date,source};
    if (sessions) {
        const security = quote.inventoryIsin || quote.isin;
        if (!Number.isFinite(quote.close) || quote.close<=0 || (quote.mic && quote.mic!==mic) ||
            (security && row.isin && security!==row.isin) ||
            (row.c ? quote.ticker : quote.listingId)!==id)
            throw Error('Selected quote identity differs');
        sessions.push({...observation, mic, isin:row.isin||null, currency:quote.currency,
            retained:quote.priceStatus==='retained', incomplete:quote.sessionComplete===false});
    }
    if(quote.priceStatus==='retained')recovery.retained.push(observation);
    if(scanned&&!row.c)recovery.scannerFallbacks.push(observation);
    const counts = sourceDates[source] ??= {};
    counts[quote.date] = (counts[quote.date] || 0) + 1;
}

// Use recorded evidence only. Never substitute a segment ISIN for the
// registry's MIC, or infer a class from another listing of the issuer.
function evidenceIndex(file) {
    const doc=JSON.parse(readFileSync(file,'utf8'));
    if(doc.schemaVersion!==1 || !Array.isArray(doc.records) || !doc.records.length)
        throw Error('Missing identity reference');
    const byId=new Map();
    for(const r of doc.records) {
        if(!r?.listingId || byId.has(r.listingId))throw Error('Ambiguous identity reference');
        byId.set(r.listingId,r);
    }
    if(doc.verified!=null && doc.verified+doc.unresolved!==byId.size)throw Error('Partial registry');
    return {byId,reviewed:doc.reviewed};
}
function asOf(date) {
    return typeof date==='string' && /^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(date)
        && date<=a.scannedAt.slice(0,10) && Number.isFinite(Date.parse(date))
        && new Date(date).toISOString().slice(0,10)===date;
}
function reviewGap(gap,registry,oslo) {
    const {id,mic,figi,isin}=gap;
    const ref=registry.byId.get(id), segment=oslo.byId.get(id);
    const matches=(doc,key)=>doc.registryMic===mic && doc[key]===figi && !!figi
        && id==='registry:'+mic+':'+figi;
    const verified=ref && matches(ref,'figi') && asOf(ref.checkedAt)
        && ref.status==='verified' && sourceQueue.validISIN(ref.isin) && ref.isin===isin;
    const reviewed=segment && matches(segment,'registryFigi') && asOf(oslo.reviewed)
        && segment.identityStatus==='reviewed_exchange_issuer_match'
        && sourceQueue.validISIN(segment.isin) && /^[A-Z0-9]{4}$/.test(segment.mic)
        && (!isin || segment.isin===isin);
    const unresolved=ref && matches(ref,'figi') && asOf(ref.checkedAt)
        && ref.status==='unresolved' && !ref.isin && !isin;
    const conflict=gap.conflict || (id.startsWith('registry:') && !ref) || (segment && !reviewed) || (ref && !verified && !unresolved);
    let action;
    if(conflict)action='conflict';
    else if(reviewed && segment.mic!==mic)action='segment';
    else if(gap.otherClassPriced || gap.classHint || gap.multipleListings)action='shareClass';
    else if(!sourceQueue.validISIN(isin) || (id.startsWith('registry:') && !verified))action='identity';
    else if(gap.next==='review_venue_source')action='venue';
    else action='mapping';
    return {
        action, registryChecked:verified||unresolved?ref.checkedAt:null,
        segment:reviewed?{mic:segment.mic,isin:segment.isin,reviewed:oslo.reviewed}:null,
        // Product-level policy never establishes a grant for a listing.
        rights:{collection:'unverified',display:'unverified',retention:'unverified',export:'unverified'}
    };
}
function reviewGaps() {
    const registry=evidenceIndex('data/registry-isin-v1.json');
    const oslo=evidenceIndex('data/oslo-source-identities-n59c.json');
    const counts={retired:recovery.excluded.length,conflict:0,segment:0,shareClass:0,identity:0,venue:0,mapping:0};
    const decisions=recovery.missing.map(gap=>reviewGap(gap,registry,oslo));
    decisions.forEach((review,i)=>{
        recovery.missing[i].review=review;
        counts[review.action]++;
    });
    return {status:'review',counts};
}
let gapReview;
try { gapReview=reviewGaps(); }
catch { gapReview={status:'unavailable'}; }
console.log(JSON.stringify({
    ...(sessions ? {sessions, venueCalendar:d.signals.venueCalendar} : {}),
    gapReview, recovery, generation:a.generation, scannedAt:a.scannedAt, baseline:a.baseline,
    gridAdded:a.gridAdded, onboarded:a.onboarded, scanned:a.scanned,
    companies:a.companies, listed:a.listed, unlisted:a.unlisted,
    pricedCompanies:a.pricedCompanies, noPricedClass:a.noPricedClass.length,
    listings:a.listings, dated:a.dated, missing:a.missing.length, retained:a.retained,
    intradaySelected, scanMissing:a.scanMissing, scanSelected:a.scanSelected, scanRetained:a.scanRetained,
    otherSelected:a.otherSelected, otherRetained:a.retained-a.scanRetained,
    filledElsewhere:a.filledElsewhere, sources:a.sources, dates:a.dates, sourceDates
}));
"""


def directory_audit(score, queue=None, *, _sessions=None):
    """Separate display coverage from the reviewed baseline and strict daily quality."""
    try:
        mode = ["review-sessions"] if _sessions is not None else []
        raw = subprocess.run(["node", "--input-type=module", "-e", _DIRECTORY_JS, *mode],
                             cwd=ROOT, capture_output=True, check=True, timeout=30)
        a = json.loads(raw.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise ValueError("Cannot verify complete price directory") from exc
    if _sessions is not None:
        if a.pop("venueCalendar", None) != score.get("calendarVersion"):
            raise ValueError("Calendar does not match the signed scan")
        _sessions.extend(a.pop("sessions"))
    pop = score["populations"]
    expected = {
        "scannedAt": score["generated"], "baseline": score["summary"]["listings"],
        "scanned": pop["scanner"], "gridAdded": pop["gridAdditions"],
        "onboarded": pop["onboardingExcluded"], "listings": pop["expandedDirectory"],
    }
    if any(a.get(k) != v for k, v in expected.items()):
        raise ValueError("Price directory belongs to a different population or snapshot")
    by_day = Counter()
    for days in a["sourceDates"].values():
        by_day.update(days)
    if (a["listed"] + a["unlisted"] != a["companies"]
            or a["pricedCompanies"] + a["noPricedClass"] != a["listed"]
            or a["dated"] + a["missing"] != a["listings"]
            or a["scanSelected"] + a["otherSelected"] != a["dated"]
            or not 0 <= a["filledElsewhere"] <= a["scanMissing"] <= a["scanned"]
            or not 0 <= a["scanRetained"] <= a["scanSelected"]
            or not 0 <= a["otherRetained"] <= a["otherSelected"]
            or sum(a["sources"].values()) != a["dated"]
            or sum(a["dates"].values()) != a["dated"]
            or by_day != a["dates"]
            or {s: sum(v.values()) for s, v in a["sourceDates"].items()} != a["sources"]):
        raise ValueError("Unreconciled price directory")
    if queue is not None and (queue.get("generated") != score["generated"]
                              or queue.get("totalListings") != a["baseline"]):
        raise ValueError("Recovery queue belongs to another snapshot")
    recovery = a.pop("recovery")
    history = recovery["history"]
    universe = distinct(history["connected"] + history["missing"] + history["unknown"])
    gaps = recovery["missing"] + recovery["excluded"]
    missing = distinct([r["id"] for r in gaps])
    if (len(universe) != a["listings"] or not missing <= universe or len(missing) != a["missing"]
            or len(history["connected"]) != score["summary"]["licensedHistory"]
            or len({r["issuer"] for r in gaps if not r["otherClassPriced"]}) != a["noPricedClass"]
            or sum(r["scanned"] for r in gaps) != a["scanMissing"] - a["filledElsewhere"]):
        raise ValueError("Directory recovery populations disagree")
    for key, count in (("retained", "retained"), ("scannerFallbacks", "filledElsewhere")):
        rows = recovery[key]
        if (len(rows) != a[count] or not distinct([r["id"] for r in rows]) <= universe - missing
                or any(not date_value(r["date"]) or r["date"] > a["scannedAt"][:10]
                       or r["date"] not in a["sourceDates"].get(r["source"], {}) for r in rows)):
            raise ValueError("Invalid selected observation")
    if a["gapReview"]["status"] == "review":
        counts = a["gapReview"]["counts"]
        if sum(counts.values()) != a["missing"] or counts["retired"] != len(recovery["excluded"]):
            raise ValueError("Price gap decisions disagree")
    recovery["reviewStatus"] = a["gapReview"]["status"]
    a["status"] = "reconciled"
    a["missingInScannerAfterFallback"] = a["scanMissing"] - a["filledElsewhere"]
    a["missingOutsideScanner"] = a["missing"] - a["missingInScannerAfterFallback"]
    if a["missingOutsideScanner"] < 0:
        raise ValueError("Inconsistent scanner gap counts")
    a["notice"] = ("Listed companies count once if any class has a dated price. "
                   "Unlisted companies are excluded. Retained, intraday and share-class readings can "
                   "be stale. These counts do not certify a daily close.")
    if queue is not None:
        queue["directoryRecovery"] = dict(recovery, status="reconciled", generation=a["generation"],
            scannedAt=a["scannedAt"], listings=a["listings"], dated=a["dated"],
            notice="Listing gaps after fallback. Exclusions are retired. History reflects the baseline inventory only. No collection or display rights granted.")
    return a


# Calendar evidence for the year-end break only. These overrides are private,
# expire before the next opening and never affect published calendar replays.
# https://kind.krx.co.kr/external/2026/12/17/000119/20261216003059/99303.htm
# https://zse.hr/en/non-trading-days/110
# https://www.jpx.co.jp/english/corporate/about-jpx/calendar/
# https://www.tsx.com/en/news?id=1201&year=2026
# https://english.sse.com.cn/news/newsrelease/c/c_20261231_10842936.shtml
# https://www.twse.com.tw/en/announcement/announcement/detail.html?9FCECE8DFAC711F19A80005056BE3760=
# https://www.hkex.com.hk/-/media/HKEX-Market/Services/Circulars-and-Notices/Participant-and-Members-Circulars/HKSCC/2026/ce_HKSCC_CLR_047_2026.pdf
_BREAK_DATES = {
    **dict.fromkeys(("XKRX", "XZAG", "XTKS"), "2026-12-30"),
    **dict.fromkeys(("XTSE", "XTSX", "XSHG", "XTAI", "XHKG"), "2026-12-31"),
}
_CASH_VENUES = {
    "XSTO": "Stockholm", "FNSE": "Stockholm", "XOSL": "Oslo", "XCSE": "Copenhagen",
    "XHEL": "Helsinki", "XETR": "XETRA", "XMIL": "Milan", "XSWX": "Swiss",
    "XLON": "LSE", "XAMS": "Amsterdam", "XPAR": "Paris", "XBRU": "Brussels",
    "XLIS": "Lisbon", "XMAD": "MCE", "XDUB": "Irish", "XPRA": "Prague",
    "XNAS": "NasdaqGS", "XNYS": "NYSE", "XNSE": "NSE",
}


def _review_date(mic, at, version):
    if version != freshness.CALENDAR_VERSION:
        return None
    if mic in _BREAK_DATES and date(2027, 1, 1) <= at.date() <= date(2027, 1, 3):
        return _BREAK_DATES[mic]
    venue = _CASH_VENUES.get(mic)
    if not venue or not date(2026, 12, 2) <= at.date() <= date(2027, 1, 31):
        return None
    return freshness.venue_completed_date(venue, at, calendar=version)


def _late_review(row, cache, at):
    source, mic, lid = row["source"], row["mic"], row["id"]
    if source == "Scan":
        # docs/BLUELAKE-CURRENCY-MAINTENANCE.md. Never transfer an NGM
        # listing to Stockholm, infer a provider code or convert its price.
        return "verify_ngm_identity_currency" if lid == "BLUE.ST" else "check_scanner_receipt"
    if source != "Cboe Europe":
        return "check_source_receipt"
    if mic not in ("XCSE", "XSTO", "XHEL"):
        return "review_primary_source"
    import nordic_closes as nordic
    targets = nordic.targets({lid: row}, {}, set())
    if not targets:
        return "verify_nordic_identity"
    symbol = cache.get(lid)
    if not nordic._cache_ok(symbol, targets[0], None, at.date()):
        return "verify_nordic_mapping"
    if sum(1 for r in cache.values() if r.get("code") == symbol["code"]) != 1:
        return "verify_nordic_mapping"
    return "check_existing_nordic_rotation"


def _session_review(row, at, version, cache):
    observed, source = row["date"], row["source"]
    if not date_value(observed) or observed > at.date().isoformat():
        raise ValueError("Invalid observation date")
    target = _review_date(row["mic"], at, version)
    if source == "Share class":
        status, action = "pair_only", "verify_individual_listing"
    elif not target:
        status, action = "unknown_calendar", "check_venue_calendar"
    elif row["incomplete"] or observed > target:
        status, action = "incomplete", "wait_for_completed_session"
    elif observed < target:
        status, action = "older", _late_review(row, cache, at)
    elif row["retained"]:
        status, action = "retained_on_date", "preserve_retained_status"
    else:
        status, action = "on_date", "none"
    return {k: row[k] for k in ("id", "issuer", "mic", "source", "date", "retained")} | {
        "session": target, "status": status, "action": action}


def review_listing_sessions(score):
    """Offline action queue only. Date agreement cannot certify a close or trading rights."""
    selected, queue = [], {"generated": score["generated"], "totalListings": score["summary"]["listings"]}
    directory = directory_audit(score, queue, _sessions=selected)
    recovery = queue["directoryRecovery"]
    if "directory" in score and score["directory"] != directory:
        raise ValueError("Private review differs from supplied directory snapshot")
    at = datetime.fromisoformat(directory["scannedAt"])
    if at.tzinfo is None:
        raise ValueError("Expected timestamp with offset")
    at = at.astimezone(timezone.utc)
    cache = json.loads((ROOT / "data/eodhd-symbols-v1.json").read_text(encoding="utf-8"))["symbols"]
    version = score.get("calendarVersion")
    rows = [_session_review(r, at, version, cache) for r in selected]
    for status, gaps in (("missing", recovery["missing"]), ("retired", recovery["excluded"])):
        for r in gaps:
            action = "retired" if status == "retired" else r.get("review", {}).get("action", "conflict")
            rows.append(dict(id=r["id"], issuer=r["issuer"], mic=r["mic"], date=None, source=None,
                             retained=False, session=None, status=status, action=action))
    history = recovery["history"]
    ids = distinct([r["id"] for r in rows])
    if (ids != set(history["connected"] + history["missing"] + history["unknown"])
            or Counter(r["source"] for r in selected) != directory["sources"]
            or Counter(r["date"] for r in selected) != directory["dates"]
            or sum(r["retained"] for r in selected) != directory["retained"]):
        raise ValueError("Session evidence differs from directory")
    by_source = defaultdict(Counter)
    for r in rows:
        by_source[r["source"] or "No observation"][r["action"]] += 1
    return dict(generation=directory["generation"], scannedAt=directory["scannedAt"],
                actionsBySource={name: dict(actions) for name, actions in by_source.items()},
                counts=dict(Counter(r["status"] for r in rows)), rows=rows,
                scannerFallbacks=recovery["scannerFallbacks"], publicPublication=False)


_GAP_CHECKS = {
    "retired": "Keep excluded. Check an official relisting before reopening.",
    "conflict": "Reconcile the conflicting directory and registry records.",
    "identity": "Confirm the instrument ISIN and listing identifier at this MIC.",
    "segment": "Verify the trading segment separately from the registry MIC.",
    "shareClass": "Verify this class and its own ISIN without using a sibling price.",
    "venue": "Identify a source covering this venue and trading segment.",
    "mapping": "Obtain the reviewed listing-to-provider symbol mapping.",
    "source": "Check the provider's dated instrument receipt against the mapping.",
    "stale": "Revalidate the mapping and source on the directory snapshot date.",
    "ambiguous": "Resolve duplicate or competing instrument and symbol assignments.",
    "reassigned": "Check instrument changes and the provider's symbol history.",
    "permission": "Verify listing-specific collection, display, retention and export rights.",
}


def review_directory_gaps(recovery, bindings=(), receipts=()):
    """Private, offline triage of directoryRecovery. Never invoked by the publisher.

    Supply reviewed bindings and independent provider identity receipts, one
    per listing each. Use only the normalized fields in allowed_fields. Set
    verified=True only for a current, independently verified record with no
    unresolved, revoked or superseded status. Any extra field, including a
    competing status or a claimed grant, puts the source on hold. checkedAt is
    the UTC date of identity verification, not the trade date. Require a check
    on the snapshot day rather than invent a validity period for old symbols.
    Include competing assignments across the provider universe when known.
    No receipt, including an exact match, can establish permission.
    """
    import re
    from exchange_identity import valid_isin

    stamp = recovery.get("scannedAt")
    if recovery.get("status") != "reconciled" or not isinstance(stamp, str):
        raise ValueError("Unreconciled directory")
    instant = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    if instant.tzinfo is None:
        raise ValueError("Undated directory")
    day = instant.astimezone(timezone.utc).date().isoformat()
    gaps = recovery["missing"] + recovery["excluded"]
    if len(distinct([g["id"] for g in gaps])) != recovery["listings"] - recovery["dated"]:
        raise ValueError("Incomplete directory gaps")

    def text(value):
        return (isinstance(value, str) and value.isprintable() and value.strip() == value
                and value.casefold() not in ("", "unknown", "unverified", "n/a", "none", "-"))

    owners = defaultdict(set)

    def index(rows):
        by_id = defaultdict(list)
        for row in rows:
            if not isinstance(row, dict) or not text(row.get("listingId")):
                raise ValueError("Unidentified evidence")
            key = row["listingId"]
            by_id[key].append(row)
            # Other classes and currently priced listings may also claim a symbol.
            for field in ("symbol", "instrumentId"):
                if text(row.get("provider")) and text(row.get(field)):
                    owners[row["provider"].casefold(), field, row[field].casefold()].add(key)
        return by_id

    mapped, observed = index(bindings), index(receipts)
    allowed_fields = {"listingId", "issuer", "instrumentId", "figi", "isin", "mic",
                      "segmentMic", "shareClass", "currency", "provider", "symbol",
                      "checkedAt", "evidenceRef", "verified"}

    def hold(gap):
        key = gap["id"]
        review = gap.get("review") or {}
        action = review.get("action")
        if (recovery.get("reviewStatus") != "review" or gap.get("conflict") is not False
                or action not in ("mapping", "identity", "venue", "segment", "shareClass")):
            return "conflict"
        if gap.get("observedAt") != stamp:
            return "stale"
        if action in ("segment", "identity"):
            return action
        class_hint = gap.get("classHint")
        if (action == "shareClass" or gap.get("multipleListings") or gap.get("otherClassPriced")) and not text(class_hint):
            return "shareClass"
        if not valid_isin(gap.get("isin")) or not text(gap.get("issuer")):
            return "shareClass" if class_hint else "identity"
        if not text(gap.get("mic")):
            return "venue"
        if key.startswith("registry:") and (not text(gap.get("figi")) or
                key != f"registry:{gap['mic']}:{gap['figi']}"):
            return "identity"

        expected, actual = mapped[key], observed[key]
        if len(expected) > 1 or len(actual) > 1:
            return "ambiguous"
        if not expected:
            return action
        mapping = expected[0]
        if mapping.get("checkedAt") != day:
            return "stale"
        if not actual:
            return "source"
        receipt = actual[0]
        if any(row.get("verified") is not True or not row.keys() <= allowed_fields
               for row in (mapping, receipt)):
            return "source"
        if receipt.get("checkedAt") != day:
            return "stale"
        if (not all(text(row.get("evidenceRef")) for row in (mapping, receipt))
                or mapping["evidenceRef"] == receipt["evidenceRef"]):
            return "source"
        for field in ("issuer", "isin", "mic", "figi"):
            if mapping.get(field) != gap.get(field) or receipt.get(field) != gap.get(field):
                return "reassigned"
        for field in ("instrumentId", "provider", "symbol", "currency", "shareClass", "segmentMic"):
            if not text(mapping.get(field)) or not text(receipt.get(field)):
                return {"shareClass": "shareClass", "segmentMic": "segment"}.get(field, "source")
            if mapping[field] != receipt[field]:
                return "reassigned"
        if class_hint and mapping["shareClass"] != class_hint:
            return "shareClass"
        if not all(re.fullmatch("[A-Z0-9]{4}", mapping[field]) for field in ("mic", "segmentMic")):
            return "segment"
        segment = review.get("segment")
        if mapping["segmentMic"] != gap["mic"] and not segment:
            return "segment"
        if segment and (segment.get("mic") != mapping["segmentMic"] or segment.get("isin") != gap["isin"]):
            return "segment"
        if not re.fullmatch("[A-Z]{3}", mapping["currency"]):
            return "source"
        if any(len(owners[mapping["provider"].casefold(), field, mapping[field].casefold()]) != 1
               for field in ("symbol", "instrumentId")):
            return "ambiguous"
        return "permission"

    rows = []
    for group in ("missing", "excluded"):
        for gap in recovery[group]:
            reason = "retired" if group == "excluded" else hold(gap)
            rows.append({"id": gap["id"], "hold": reason, "nextCheck": _GAP_CHECKS[reason]})
    return {"scannedAt": stamp, "rows": rows, "counts": dict(Counter(r["hold"] for r in rows)),
            "rights": dict.fromkeys(("collection", "display", "retention", "export"), "unverified")}


# Identity checks only. These are review routes, never quote endpoints.
_VENUE_ROUTES = {
    "XASX": ("AUD", ("www.asx.com.au", "announcements.asx.com.au")),
    "NOTC": ("NOK", ("www.notc.no",)),
    "XNGM": ("SEK", ("www.ngm.se",)),
    "XWAR": ("PLN", ("www.gpw.pl",)),
    "XIST": ("TRY", ("www.kap.org.tr", "kap.org.tr")),
    "MERK": ("NOK", ("live.euronext.com",)),
}


def _official_reference(url, mic):
    from urllib.parse import urlsplit
    if not isinstance(url, str) or not url.isprintable() or any(c.isspace() or c == "\\" for c in url):
        return False
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return (parts.scheme == "https" and parts.netloc in _VENUE_ROUTES[mic][1]
            and bool(parts.path.strip("/")))


def _signed_listings(admissions, generation):
    from sync_onboarding_registry import verify
    try:
        proof = admissions["proof"]
        payload = dict(proof["fields"])
        for key in ("generation", "added", "baseline", "listingRevision"):
            payload[key] = admissions[key]
        if (admissions.get("signed") is True and type(generation) is int
                and admissions["generation"] == generation
                and verify(dict(payload=payload, signature=proof["signature"]), admissions)
                == {k: admissions[k] for k in ("generation", "payloadHash", "kid")}):
            return [r for r in admissions["added"] if r["kind"] == "listed"]
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError):
        pass
    return []


def review_venue_routes(recovery, admissions, grid, oslo, records=()):
    """Private, offline only. Supply normalized, independently reviewed exchange
    records including competing assignments. checkedAt is the UTC verification
    date, not the date of the listing. Historical evidence anchors identity only.
    No provider symbol, permission, quote or public directory update is produced.
    """
    from exchange_identity import valid_isin

    report = review_directory_gaps(recovery)
    stamp = report["scannedAt"]
    day = datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(timezone.utc).date().isoformat()
    holds = {row["id"]: row["hold"] for row in report["rows"]}
    records = tuple(records)
    listed = _signed_listings(admissions, recovery.get("generation"))

    def dated(value):
        return date_value(value) is not None and value <= day

    def anchor(gap):
        lid, mic = gap["id"], gap["mic"]
        if holds[lid] == "segment":
            segment = gap["review"].get("segment") or {}
            if (mic != "XOSL" or segment.get("mic") != "MERK"
                    or lid != f"registry:XOSL:{gap.get('figi')}" or not gap.get("figi")
                    or oslo.get("schemaVersion") != 1 or not dated(oslo.get("reviewed"))
                    or segment.get("reviewed") != oslo["reviewed"]
                    or gap.get("isin") not in (None, segment.get("isin"))):
                return "segment"
            refs = [r for r in oslo.get("records", []) if r.get("listingId") == lid
                    or r.get("registryFigi") == gap["figi"] or r.get("isin") == segment.get("isin")]
            if len(refs) != 1:
                return "ambiguous" if refs else "segment"
            ref = refs[0]
            if (ref.get("listingId") != lid or ref.get("registryFigi") != gap["figi"]
                    or ref.get("registryMic") != mic or ref.get("mic") != "MERK"
                    or ref.get("isin") != segment.get("isin") or ref.get("currency") != "NOK"
                    or ref.get("identityStatus") != "reviewed_exchange_issuer_match"
                    or ref.get("quoteEligibility") != "segment_source_review_required"
                    or not _official_reference(ref.get("source"), "MERK")):
                return "segment"
            return ref, ref.get("registryName")
        if mic == "XIST":
            refs = [r for r in grid.get("records", []) if r.get("id") == lid
                    or r.get("isin") == gap["isin"]]
            if len(refs) != 1:
                return "ambiguous" if refs else "grid"
            ref = refs[0]
            if (grid.get("schemaVersion") != 1 or not dated(grid.get("reviewed"))
                    or not dated(ref.get("isinReviewed")) or ref["isinReviewed"] > grid["reviewed"]
                    or ref.get("identityStatus") != "source_linked_listing_reference"
                    or ref.get("isinEvidence") != "official_disclosure"
                    or not all(_official_reference(ref.get(k), mic) for k in ("listingSource", "isinSource"))
                    or ref.get("id") != lid or lid != f"grid:{mic}:{ref.get('symbol')}"):
                return "grid"
        elif mic in ("NOTC", "XASX", "XNGM", "XWAR"):
            refs = [r for r in listed if r.get("isin") == gap["isin"]
                    or f"{r.get('symbol')}.{r.get('mic')}" == lid]
            if len(refs) != 1:
                return "ambiguous" if refs else "admission"
            ref = refs[0]
            if (ref.get("status") != "enabled" or ref["id"] != f"listing:{mic}:{ref.get('symbol')}"
                    or lid != f"{ref.get('symbol')}.{mic}"):
                return "admission"
        else:
            return "venue"
        if ref.get("mic") != mic or ref.get("isin") != gap["isin"]:
            return "conflict"
        return ref, ref.get("name")

    def check(gap, row):
        lid = gap["id"]
        if holds[lid] not in ("venue", "segment"):
            return holds[lid]
        if gap.get("conflict") is not False:
            return "conflict"
        if gap.get("issuer") != lid or gap.get("otherClassPriced") or gap.get("multipleListings"):
            return "issuer"
        seed = anchor(gap)
        if isinstance(seed, str):
            return seed
        ref, name = seed
        mic, symbol, isin = ref["mic"], ref.get("symbol"), ref.get("isin")
        if not valid_isin(isin) or not all(isinstance(s, str) and s.strip() for s in (name, symbol)):
            return "identity"
        currency, _ = _VENUE_ROUTES[mic]
        if any(r.get("currency", currency) != currency for r in (ref, gap)):
            return "currency"
        if (ref.get("segmentMic", mic) != mic or gap.get("segmentMic", mic) != mic
                or (holds[lid] == "venue" and gap["review"].get("segment") is not None)):
            return "segment"
        if (ref.get("status", "enabled") != "enabled"
                or any(k in r for r in (ref, gap) for k in ("superseded", "suspended", "revoked", "expired"))):
            return "conflict"
        expected = dict(listingId=lid, issuer=name, isin=isin, mic=gap["mic"], segmentMic=mic,
                        exchangeSymbol=symbol, currency=currency)
        row["reference"] = expected
        matches = [r for r in records if r.get("listingId") == lid or r.get("isin") == isin
                   or (r.get("segmentMic") == mic and str(r.get("exchangeSymbol")).casefold() == symbol.casefold())]
        if len(matches) != 1:
            return "ambiguous" if matches else "exchangeRecord"
        actual = matches[0]
        if (actual.keys() != expected.keys() | {"checkedAt", "source", "shareClass", "status"}
                or actual.get("status") != "verified_current"
                or not _official_reference(actual.get("source"), mic)):
            return "source"
        if actual["checkedAt"] != day:
            return "stale"
        for field, value in expected.items():
            if actual[field] != value:
                return field
        share = actual["shareClass"]
        if (share not in ("ordinary", "A", "B") or share != (gap.get("classHint") or "ordinary")
                or ref.get("shareClass", share) != share):
            return "shareClass"
        row["route"] = dict(expected, shareClass=share, source=actual["source"], checkedAt=day)
        return "providerReview"

    rows = []
    for gap in recovery["missing"]:
        if (gap.get("review") or {}).get("action") in ("venue", "segment"):
            row = {"id": gap["id"]}
            row["nextCheck"] = check(gap, row)
            rows.append(row)
    return {"scannedAt": stamp, "rows": rows, "rights": report["rights"]}


def attach_directory(score, queue=None):
    try:
        score["directory"] = directory_audit(score, queue)
    except ValueError:
        # Never present incomplete evidence as zero or erase the original V105 audit.
        score["directory"] = {"status": "unavailable", "notice": "Could not reconcile all directory inputs."}
        if queue is not None:
            queue["directoryRecovery"] = {"status": "unavailable"}
        print("V105 directory audit unavailable. Check the signed directory and price snapshots.", file=sys.stderr)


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
    attach_directory(summary, queue)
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
