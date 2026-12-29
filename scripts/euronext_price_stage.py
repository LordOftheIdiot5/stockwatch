"""Derive gated, source-dated last-trade candidates from official Euronext files.

An observed last eligible trade is NOT the exchange official close, may not be
complete, and cannot be publicly displayed or retained without source rights.
Default: only aggregate counts in CI, no quotes, identifiers or vendor rows.
"""
from __future__ import annotations
import json,hashlib,sys
from collections import Counter,defaultdict
from decimal import Decimal,InvalidOperation
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
from euronext_normalizer import rows
from euronext_condition_evidence import FIELDS
from euronext_price_coverage import MARKETS,ROOT
from expanded_euronext_coverage import joined
from delayed_exchange import downloaded,eur_url
from listing_identity_batch import run
from private_trade_bars import ZONES,ts

# EXACT condition tuples observed in 2026-11-19 Oslo source. All unknown
# combinations quarantine the entire affected instrument/session.
ELIGIBLE={
 ("1","-","-","-","-","ALGO","-","-","MONE",""),
 ("1","-","-","-","-","-","-","-","MONE",""),
}
EXCLUDED={
 ("3","-","-","RFPT","-","ALGO","-","-","MONE",""),
 ("3","-","-","RFPT","-","-","-","-","MONE",""),
 ("4","-","-","-","-","-","-","-","MONE",""),
}
def positive(value):
    try:d=Decimal(str(value))
    except (ValueError,InvalidOperation,TypeError):raise ValueError("invalid number") from None
    if not d.is_finite() or d<=0:raise ValueError("non-positive number")
    return d

def stage(raw,expected):
    """Return ephemeral in-memory dated last eligible trades for exact pairs.

    expected: {(isin,mic):[one already-reconciled listing id]}. Never serialize
    or log raw data, candidate IDs, prices, or matched currency without rights.
    """
    if any(len(ids)!=1 for ids in expected.values()):raise ValueError("ambiguous exact listing")
    it=iter(rows(raw));fields=next(it)
    if not set(FIELDS).issubset(fields):raise ValueError("mandatory condition fields missing")
    seen=defaultdict(dict);blocked=set();matched=set();stats=Counter()
    for row in it:
        pair=(row["MifidInstrumentID"].strip(),row["Venue"].strip())
        if pair not in expected:continue
        stats["sourceMatchedRows"]+=1;matched.add(pair)
        mic=pair[1]
        if mic not in ZONES:raise ValueError("unexpected MIC")
        stamp=row["TradingDateTime"].strip()
        try:
            trade=ts(stamp);published=ts(row["PublicationDateTime"].strip())
            local=trade.astimezone(ZoneInfo(ZONES[mic])).date().isoformat()
        except (ValueError,TypeError,KeyError):raise ValueError("malformed timestamp in matching trade") from None
        key=pair+(local,)
        flags=tuple(row[c].strip() for c in FIELDS)
        # Any unrecognised condition, correction, or non-price-forming report
        # invalidates that session instead of silently selecting a wrong last.
        if flags not in ELIGIBLE|EXCLUDED or published<trade:
            blocked.add(key);stats["unknownOrRevision"]+=1;continue
        uid=row["TradeUniqueIdentifier"].strip()
        try:
            price=positive(row["MifidPrice"]);quantity=positive(row["MifidQuantity"])
        except ValueError:
            blocked.add(key);stats["invalidNumeric"]+=1;continue
        currency=row["MifidCurrency"].strip()
        if not uid or len(uid)>200 or not currency.isalpha() or len(currency)!=3 or currency!=currency.upper():
            blocked.add(key);stats["invalidIdentityOrCurrency"]+=1;continue
        sig=(trade,published,str(price),str(quantity),currency,flags)
        old=seen[key].get(uid)
        if old is not None and old!=sig:
            blocked.add(key);stats["conflictingTradeIds"]+=1;continue
        seen[key][uid]=sig
    candidates=[];reasons=Counter()
    for key,observations in sorted(seen.items()):
        if key in blocked:reasons["blocked"]+=1;continue
        eligible=[(uid,s) for uid,s in observations.items() if s[-1] in ELIGIBLE]
        if not eligible:reasons["withoutCentralBookTrades"]+=1;continue
        currencies={s[4] for _,s in eligible}
        if len(currencies)!=1:reasons["mixedCurrency"]+=1;continue
        last_time=max(s[0] for _,s in eligible)
        latest=[s for _,s in eligible if s[0]==last_time]
        if len({s[2] for s in latest})!=1:reasons["ambiguousLastTrade"]+=1;continue
        # Float is never used to choose or compare the original trade price.
        candidates.append({"listingId":expected[key[:2]][0],"mic":key[1],"date":key[2],
            "currency":next(iter(currencies)),"lastTradePrice":latest[0][2],
            "lastTradeAt":last_time.isoformat(),"lastPublicationAt":max(s[1] for s in latest).isoformat(),"observedEligibleTrades":len(eligible),
            "classification":"observed_central_order_book_last_trade_not_official_close",
            "officialClose":False,"publicPublicationAllowed":False,"historicalRetentionApproved":False})
    # Include unknown-only sessions: otherwise an invalid last trade could
    # appear simply as an unmatched security rather than an actual quarantine.
    reasons["blocked"]+=len(blocked-set(seen))
    stats["matchedPairs"]=len(matched);stats["derivedSessions"]=len(candidates)
    return candidates,{"counts":dict(stats),"quarantined":dict(reasons)}

def stage_failure(exc,step,market=None):
    known={"ambiguous exact listing","mandatory condition fields missing","unexpected MIC","malformed timestamp in matching trade","Invalid exchange source scope","No bounded derived observations","Duplicate or unmatched quote","Future session","Public data / rights claim prohibited","Invalid quote metadata","Invalid price","Invalid price precision","Inconsistent venue-local session date","Invalid source provenance","Missing source data for a scope","Private archive readback mismatch","Invalid private archive receipt","duplicate inventory","duplicate latest quote","no eligible current display observations","price","snapshot size","current snapshot readback"}
    return {"stage":step if step in {"download","parse","retain","display"} else "unknown","market":market if market in MARKETS.values() else None,"type":type(exc).__name__ if type(exc).__name__ in {"ValueError","HTTPError","URLError","TimeoutError","OSError","KeyError","TypeError","BadZipFile","ClientError","Error"} else "other","reason":str(exc) if type(exc) is ValueError and str(exc) in known else "unclassified"}

def inspect(queue,candidates,fetch=downloaded,window="PREVIOUS_TRADING_DAY",retain=None,latest_only=False,display=None):
    groups,total,added=joined(queue,candidates)
    out=[];private_candidates=[]
    for market,expected in sorted(groups.items()):
        try:
            raw=fetch(eur_url(market,window))
        except Exception as exc:
            print("EURONEXT_STAGE_DIAGNOSTIC "+json.dumps(stage_failure(exc,"download",market)),flush=True)
            raise
        try:
            staged,stats=stage(raw,expected)
        except Exception as exc:
            print("EURONEXT_STAGE_DIAGNOSTIC "+json.dumps(stage_failure(exc,"parse",market)),flush=True)
            raise
        if latest_only:
            # Keep one actual last trade per listing, with its original session.
            latest={}
            today=datetime.now(timezone.utc).astimezone(ZoneInfo(ZONES[next(iter(expected))[1]])).date().isoformat()
            for q in staged:
                if q["date"]>=today:continue
                if q["listingId"] not in latest or q["date"]>latest[q["listingId"]]["date"]:
                    latest[q["listingId"]]=q
            staged=list(latest.values())
        private_candidates.extend(staged)
        out.append({"market":market,"sourceSha256":hashlib.sha256(raw).hexdigest(),
            "eligibleListings":sum(map(len,expected.values())),
            "ephemeralDatedObservations":len(staged),"observedDates":dict(Counter(q["date"] for q in staged)),**stats})
    summary={"pendingListings":total,"newIdentityCandidates":added,
        "eligibleListings":sum(x["eligibleListings"] for x in out),
        "ephemeralDatedObservations":len(private_candidates),
        "markets":out,"publishedPrices":0,"officialCloses":0,
        "rawRowsRetained":0,"internalArchiveWritten":False}
    # Metadata-only checkpoint survives later retention/publication failure.
    print("EURONEXT_ACQUISITION_RECEIPT "+json.dumps({"eligibleListings":summary["eligibleListings"],"ephemeralDatedObservations":summary["ephemeralDatedObservations"],"markets":[{"market":m["market"],"observedDates":m["observedDates"],"ephemeralDatedObservations":m["ephemeralDatedObservations"],"quarantined":m["quarantined"]} for m in out],"publicPublication":False},sort_keys=True),flush=True)
    # Retention and display validate only markets that produced observations.
    # Preserve the full market receipt, including quarantined/empty markets.
    # Never filter observations themselves or relax the strict archive validator.
    nonempty=[m for m in out if m["ephemeralDatedObservations"]>0]
    empty=[m["market"] for m in out if m["ephemeralDatedObservations"]==0]
    if retain is not None or display is not None:
        if not private_candidates:raise ValueError("No bounded derived observations")
        actual=Counter(MARKETS[q["mic"]] for q in private_candidates)
        expected={m["market"]:m["ephemeralDatedObservations"] for m in nonempty}
        if dict(actual)!=expected:raise ValueError("market receipt count mismatch")
        summary["emptyMarketsExcludedFromStorage"]=empty
    if retain is not None:
        try:
            receipt=retain(private_candidates,nonempty)
        except Exception as exc:
            print("EURONEXT_STAGE_DIAGNOSTIC "+json.dumps(stage_failure(exc,"retain")),flush=True)
            raise
        if receipt.get("publicPublication") is not False or receipt.get("readbackVerified") is not True or receipt.get("retainedObservations")!=len(private_candidates):
            raise ValueError("Invalid private archive receipt")
        summary.update(internalArchiveWritten=True,retainedPrivateDatedObservations=receipt["retainedObservations"],readbackVerified=True)
        print("EURONEXT_RETENTION_RECEIPT "+json.dumps({"retainedPrivateDatedObservations":receipt["retainedObservations"],"readbackVerified":True,"markets":[m["market"] for m in nonempty],"emptyMarkets":empty,"publicPublication":False}),flush=True)
    if display is not None:
        try:
            summary.update(display(private_candidates,nonempty))
        except Exception as exc:
            print("EURONEXT_STAGE_DIAGNOSTIC "+json.dumps(stage_failure(exc,"display")),flush=True)
            raise
    print("EURONEXT_PRICE_STAGE "+json.dumps(summary,sort_keys=True),flush=True)
    return summary

def main():
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retain-private",action="store_true",help="Requires explicit approved private R2 retention scope")
    args=parser.parse_args()
    archive=None
    if args.retain_private:
        from euronext_last_trade_r2 import archive_live
        archive=archive_live
    queue=json.loads((ROOT/"data/price-source-queue-v1.json").read_text())
    run("euronext",inspect_candidates=lambda ids:inspect(queue,ids,retain=archive))

if __name__=="__main__":
    try:main()
    except Exception as exc:
        print("EURONEXT_STAGE_FAILED "+type(exc).__name__,flush=True)
        raise SystemExit(1) from None


def completed_window(groups,now,fetch=downloaded):
    """One in-memory current-day file per approved market, after session close only."""
    from datetime import timedelta
    from price_freshness import venue_completed_date,session_day
    markets={"OSL":"Oslo","AMS":"Amsterdam","PAR":"Paris"}
    selected=[]; receipts=[]
    for market,expected in sorted(groups.items()):
        if market not in markets or not expected:continue
        venue=markets[market]
        today=now.astimezone(ZoneInfo(ZONES[next(iter(expected))[1]])).date()
        if (not session_day(venue,today)
                or venue_completed_date(venue,now-timedelta(minutes=20))!=str(today)):
            continue
        raw=fetch(eur_url(market,"CURRENT_TRADING_DAY"))
        rows,_=stage(raw,expected)
        exact=[r for r in rows if r["date"]==str(today)
               and ts(r["lastTradeAt"])<=ts(r["lastPublicationAt"])<=now-timedelta(minutes=15)]
        if not exact:continue
        selected.extend(exact)
        receipts.append({"market":market,"eligibleListings":len(expected),
                         "sourceSha256":hashlib.sha256(raw).hexdigest()})
    return selected,receipts
