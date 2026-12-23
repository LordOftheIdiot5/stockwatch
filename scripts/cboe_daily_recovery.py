"""Cboe EU regulatory full-day equity trade review, never publish or retain raw files."""
import argparse,csv,io,json,re,os
from collections import Counter,defaultdict
from datetime import datetime,timezone,timedelta
from decimal import Decimal
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.parse import urlsplit
from aquis_daily_recovery import ROOT,private_records
from exchange_identity import valid_isin
MAX_BYTES=256*1024*1024
MAX_ROWS=3000000
CCY={"XSTO":"SEK","XCSE":"DKK","XHEL":"EUR","XOSL":"NOK","XETR":"EUR","XPAR":"EUR","XAMS":"EUR","XSWX":"CHF","XMAD":"EUR","XWBO":"EUR","XLON":"GBP"}
FIELDS=[
 {"tradingdatetime","tradedatetime","tradingdateandtime","tradetime","updatetime"},
 {"instrumentid","instrumentidentificationcode","isin"},
 {"price"},{"pricecurrency","currency"},{"pricenotation"},{"quantity"},
 {"venue","venueofexecution","executionvenue"},{"tradingsystem"},
 {"publicationdatetime","publicationdateandtime","publicationtime"},
 {"publicationvenue","venueofpublication"},{"transactionid","transactionidentificationcode","transactioncode"},{"flags","tradeflags"}]
def stamp(v):
    if not re.fullmatch(r"\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d\.\d{6}(?:Z)?",v):raise ValueError("timestamp schema")
    return datetime.fromisoformat(v.removesuffix("Z")).replace(tzinfo=timezone.utc)
def mapping(inventory,extra):
    known={r["id"]:r for r in inventory}
    if len(known)!=len(inventory):raise ValueError("duplicate inventory")
    by_id={}
    for r in inventory:
        if r.get("mic") in CCY and valid_isin(r.get("isin") or ""):
            by_id[r["id"]]=(r["isin"],CCY[r["mic"]])
    for r in extra:
        i=r["listingId"];mic=r["mic"]
        if i not in known or known[i]["mic"]!=mic or CCY.get(mic)!=r.get("currency") or not valid_isin(r["isin"]):continue
        k=(r["isin"],r["currency"])
        if i in by_id and by_id[i]!=k:raise ValueError("identity conflict")
        by_id[i]=k
    pairs=defaultdict(list)
    for i,k in by_id.items():pairs[k].append(i)
    return {k:v[0] for k,v in pairs.items() if len(v)==1},known
def expanded_inventory(base,expansion):
    # Only existing reviewed listing identities enter this source's mapping.
    # No new source or quote rights are implied by a research listing.
    if expansion.get("schemaVersion")!=1 or expansion.get("baselineCount")!=len(base):
        raise ValueError("expanded inventory scope")
    ids={r["id"] for r in base}
    if len(ids)!=len(base):raise ValueError("duplicate inventory")
    pairs={(r["isin"],r["mic"]) for r in base if r.get("isin") and r.get("mic")}
    accepted=[]
    for r in expansion["records"]:
        i=r["id"]
        if i in ids or not i.startswith("grid:") or r.get("baselineMember") is not False or r.get("priceDate") is not None or r.get("priceStatus")!="not_connected":
            raise ValueError("invalid expansion")
        ids.add(i)
        if r.get("mic") not in CCY or not valid_isin(r.get("isin") or ""):continue
        if not str(r.get("listingSource","")).startswith("https://"):raise ValueError("missing listing source")
        pair=(r["isin"],r["mic"])
        if pair in pairs:raise ValueError("duplicate exact listing")
        pairs.add(pair)
        accepted.append({"id":i,"name":r["name"],"mic":r["mic"],"isin":r["isin"],"priceDate":None})
    return base+accepted
def acquire(url):
    u=urlsplit(url)
    if u.scheme!="https" or u.netloc!="cdn.cboe.com" or u.query or u.fragment or not re.fullmatch(r"/data/europe/equities/delayed_data/[^/]+/[A-Za-z0-9]+/(?:[A-Za-z0-9_-]+/)?eqt_(?:trade|posttrade)_CEUX_\d{8}_daily\.csv",u.path,re.I):raise ValueError("source URL")
    with urlopen(Request(url,headers={"User-Agent":"Nordl Stockwatch research (+https://stocks.nordl.dev/)","Accept-Encoding":"identity"}),timeout=90) as r:
        if r.status!=200 or r.geturl()!=url:raise ValueError("source response")
        raw=r.read(MAX_BYTES+1)
    if not 0<len(raw)<=MAX_BYTES:raise ValueError("source size")
    return raw
def review(raw,targets,known,now,live_missing=None,eod=None,withheld=None):
    if not 0<len(raw)<=MAX_BYTES:raise ValueError("source size")
    reader=csv.reader(io.StringIO(raw.decode("utf-8-sig"),newline=""),strict=True)
    header=next(reader)
    fields=[re.sub("[^a-z0-9]","",x.lower()) for x in header]
    print("CBOE_HEADER "+json.dumps(fields),flush=True)
    if len(fields)!=12 or any(x not in allowed for x,allowed in zip(fields,FIELDS)):raise ValueError("header mismatch")
    rows={};blocked=set();cancel=set();counts=Counter();dates=Counter()
    for n,r in enumerate(reader,1):
        if n>MAX_ROWS:raise ValueError("row cap")
        if len(r)!=12:raise ValueError("row width")
        t,isin,price,currency,notation,qty,venue,system,pub,pubvenue,tid,flags=[x.strip() for x in r]
        counts["rows"]+=1
        ident=targets.get((isin,currency))
        if not ident:continue
        counts["matched"]+=1
        if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,52}",tid):blocked.add(ident);continue
        key=(venue,tid)
        tags={x.strip() for x in flags.split(",") if x.strip()}
        if tags&{"CANC","AMND"}:
            cancel.add(key)
            if withheld is not None:withheld.add(ident)
            if "AMND" in tags:blocked.add(ident)
            counts["corrections"]+=1;continue
        if venue!="CEUX" or pubvenue!="CEUX" or system!="CLOB" or notation!="MONE" or tags-{"ALGO"}:
            counts["excluded"]+=1;continue
        try:
            trade,publication=stamp(t),stamp(pub)
            if not trade<=publication<=now-timedelta(minutes=15) or not 1<=(now.date()-trade.date()).days<=4:raise ValueError("date")
            if not re.fullmatch(r"\d+\.\d{4}",price) or not re.fullmatch(r"\d+(?:\.\d+)?",qty) or Decimal(price)<=0 or Decimal(qty)<=0:raise ValueError("price")
        except (ValueError,ArithmeticError):
            blocked.add(ident);continue
        dates[str(trade.date())]+=1
        value=(ident,trade,publication,Decimal(price))
        if key in rows and rows[key]!=value:blocked.update((ident,rows[key][0]));continue
        rows[key]=value
    if len(dates)!=1:raise ValueError("not a single eligible session")
    by=defaultdict(list)
    for k,(i,t,p,v) in rows.items():
        if k not in cancel and i not in blocked:by[i].append((t,p,v))
    eligible=set(); identities={i:(isin,ccy) for (isin,ccy),i in targets.items()}
    for i,rs in by.items():
        first=min(t for t,_,_ in rs);latest=max(t for t,_,_ in rs)
        opens={v for t,_,v in rs if t==first};closes={v for t,_,v in rs if t==latest}
        if len(closes)!=1 or len(opens)!=1:
            if withheld is not None:withheld.add(i)
            continue
        eligible.add(i)
        if eod is not None:
            isin,ccy=identities[i]
            eod.append({"listingId":i,"isin":isin,"mic":known[i]["mic"],"executionMic":"CEUX","currency":ccy,"date":str(latest.date()),"open":str(next(iter(opens))),"high":str(max(v for _,_,v in rs)),"low":str(min(v for _,_,v in rs)),"close":str(next(iter(closes))),"eligibleTradeCount":len(rs),"kind":"observed_ceux_clob_daily_ohlc","officialClose":False})
    if withheld is not None:withheld.update(blocked)
    missing=Counter(known[i]["mic"] for i in eligible if not known[i].get("priceDate"))
    remaining=Counter(known[i]["mic"] for i in eligible if live_missing is not None and i in live_missing)
    return dict(counts)|{"missingCurrent":sum(remaining.values()) if live_missing is not None else None,"missingCurrentByMic":dict(remaining),"tradeDate":next(iter(dates)),"targetMappings":len(targets),"eligibleListings":len(eligible),"missingBaseline":sum(missing.values()),"missingByMic":dict(missing),"blockedListings":len(blocked),"publicPublication":False}
def prior_candidates(current,prior,withheld,missing,now):
    """Review only. Preserve the latest actual date; never fill corrections."""
    current_ids={r["listingId"] for r in current}
    if not current or not prior or len(current_ids)!=len(current) or len({r["listingId"] for r in prior})!=len(prior):raise ValueError("invalid session candidate scope")
    latest={r["date"] for r in current};earlier={r["date"] for r in prior}
    if len(latest)!=1 or len(earlier)!=1:raise ValueError("mixed source sessions")
    d1=datetime.fromisoformat(next(iter(latest))).date();d2=datetime.fromisoformat(next(iter(earlier))).date()
    if not d2<d1<now.date() or not 1<=(now.date()-d2).days<=4:raise ValueError("prior session outside existing expiry")
    eligible=[r for r in prior if r["listingId"] not in current_ids and r["listingId"] not in withheld]
    recovered=[r for r in eligible if missing is not None and r["listingId"] in missing]
    return {"latestDate":str(d1),"earlierDate":str(d2),"latestEligible":len(current),"earlierEligible":len(prior),"additionalEligible":len(eligible),"combinedMissingRecovered":len(recovered) if missing is not None else None,"byMic":dict(Counter(r["mic"] for r in recovered)),"recoveredListingIds":sorted(r["listingId"] for r in recovered),"published":False,"rawRowsRetained":False}

# These are public directory IDs only. No provider identification mapping is stored here.
REVIEWED = frozenset((
    'ref:XAMS:ASM',
    'registry:XCSE:BBG000BLV7S0',
    'registry:XHEL:BBG000BVTW60',
    'registry:XHEL:BBG000LXHPB7',
    'registry:XOSL:BBG000BDCGZ1',
    'registry:XOSL:BBG000BGKF87',
    'registry:XOSL:BBG000BK0DQ5',
    'registry:XOSL:BBG000BPVNF0',
    'registry:XOSL:BBG000C33229',
    'registry:XOSL:BBG000C9S737',
    'registry:XOSL:BBG000CHPTC4',
    'registry:XOSL:BBG000CJSQG9',
    'registry:XOSL:BBG000GZMBS5',
    'registry:XOSL:BBG000JSQ5T6',
    'registry:XOSL:BBG003CC3287',
    'registry:XOSL:BBG006FCV2Q6',
    'registry:XOSL:BBG007P8KLP3',
    'registry:XOSL:BBG008NN03P2',
    'registry:XOSL:BBG0099WSVD7',
    'registry:XOSL:BBG00B45YNW6',
    'registry:XOSL:BBG00K64JXC4',
    'registry:XOSL:BBG00P35HCT3',
    'registry:XOSL:BBG00P4FBY63',
    'registry:XOSL:BBG00WYWVWB4',
    'registry:XOSL:BBG00ZDZZ350',
    'registry:XOSL:BBG011C7K335',
    'registry:XOSL:BBG01N74YYH2',
    'registry:XSTO:BBG000BQG7Y9',
    'registry:XSTO:BBG00MJLWLZ4',
))


def registry_targets(registry, references, fixed, private):
    """Unique ISIN + primary MIC + exact unit. Trades without a primary MIC must resolve uniquely."""
    identities = {}
    conflicts = set()
    for i, row in registry.items():
        if row['id'] != i:
            raise ValueError('unstable listing ID')
        if valid_isin(row.get('isin') or ''):
            identities[i] = row['isin']
    for source, rows in [('reviewed', fixed), ('private', private)]:
        for x in rows:
            i = x.get('listingId')
            r = registry.get(i)
            if not r or r['mic'] not in CCY or r['mic'] != x.get('mic'):
                continue
            if source == 'private' and (x.get('reviewRequired') is not True or x.get('pricePublicationAllowed') is not False
                    or x.get('status') != 'exact_candidate_join' or not x.get('figi') or r.get('figi') != x['figi']):
                continue
            if not valid_isin(x.get('isin') or ''):
                continue
            if i in identities and identities[i] != x['isin']:
                conflicts.add(i)
            if x.get('currency') == CCY[r['mic']]:
                identities[i] = x['isin']
    groups = defaultdict(list)
    for i, isin in identities.items():
        mic = registry[i]['mic']
        if mic in CCY:
            groups[isin, CCY[mic]].append(i)
    targets = {}
    for (isin, unit), ids in groups.items():
        if len(ids) != 1 or ids[0] in conflicts:
            continue
        i = ids[0]
        r = registry[i]
        if r.get('currency') and r['currency'] != unit:
            continue
        # No automatic GBX/GBP conversion. Prices need a reviewed scale first.
        if unit != 'GBX' and references.get((isin, r['mic'], unit)) == 1:
            targets[isin, unit] = i
    return targets


def dated_dxe(session):
    from cboe_reference_probe import DXE_URL, LIMIT, dxe_index
    url = DXE_URL + '?selectedDate=' + session.isoformat()
    with urlopen(Request(url, headers={'User-Agent':'Nordl Research (https://stocks.nordl.dev/)',
                                      'Accept':'text/csv'}), timeout=30) as response:
        if response.status != 200 or response.geturl() != url:
            raise ValueError('DXE response')
        return dxe_index(response.read(LIMIT+1), session)


def oslo_reference(now):
    from lseg_current_n75 import storage_client
    from euronext_reference_refresh import current_reference
    from euronext_daily_receipt import RECEIPT_SHA
    doc = current_reference(storage_client(dict(os.environ)), RECEIPT_SHA, now)
    if (doc['source'] != 'ESMA FIRDS' or doc['group'] != 'euronext' or
            not 0 <= (now.date() - datetime.fromisoformat(doc['sourceDate']).date()).days <= 14):
        raise ValueError('Euronext identity receipt')
    return [r for r in doc['records'] if r['mic'] == 'XOSL']


def refresh_targets(known, legacy, fixed, nordic, url, now):
    match = re.fullmatch(r'https://cdn[.]cboe[.]com/data/europe/equities/delayed_data/'
                         r'eqt_trade_CEUX/[a-z0-9]+/daily/eqt_trade_CEUX_([0-9]{8})_daily[.]csv', url)
    if not match:
        raise ValueError('CEUX daily file required')
    session = datetime.strptime(match[1], '%Y%m%d').date()
    if session.weekday() >= 5 or not 1 <= (now.date()-session).days <= 4:
        raise ValueError('expected completed session')
    # Never let an older mapping bypass the dated reference, even for overlap.
    result = {k:i for k,i in legacy.items() if i not in REVIEWED}
    try:
        references = dated_dxe(session)
        try:
            oslo = oslo_reference(now)
        except Exception as exc:
            print('::warning::Oslo receipt unavailable, retaining dated closes ' + type(exc).__name__)
            oslo = []
        resolved = registry_targets(known, references, fixed, nordic + oslo)
        for key, i in resolved.items():
            if i in REVIEWED and key not in result:
                result[key] = i
    except Exception as exc:
        print('::warning::Daily DXE validation unavailable, retaining dated closes ' + type(exc).__name__)
    count = len(REVIEWED.intersection(result.values()))
    if count < len(REVIEWED):
        print('::warning::Some approved CEUX identities could not be verified for this date')
    print('CBOE_DXE_CHECK', session, count, 'of', len(REVIEWED))
    return result


def eligible_daily(rows, withheld):
    return [r for r in rows if r['listingId'] not in withheld]


def main():
    p=argparse.ArgumentParser();p.add_argument("--url-file",required=True,type=Path);p.add_argument("--validate-eod",action="store_true");p.add_argument("--publish-eod",action="store_true");p.add_argument("--prior-url-file",type=Path);args=p.parse_args()
    if args.prior_url_file and (args.publish_eod or not args.validate_eod):raise ValueError("prior session acquisition is review-only")
    if args.publish_eod and not args.validate_eod:raise ValueError("EOD validation required")
    now=datetime.now(timezone.utc)
    inv=json.loads((ROOT/"data/listing-coverage-v1.json").read_text())["records"]
    from oslo_source_identities_n59c import load
    inv=load(inv)
    inv=expanded_inventory(inv,json.loads((ROOT/"data/grid-listing-expansion-v1.json").read_text()))
    # Companies added through the onboarding admin join automatically (checked MIC + ISIN).
    from onboarded_inventory import load as with_onboarded
    inv=with_onboarded(inv)
    fixed=json.loads((ROOT/"scripts/nasdaq_official_csv_targets.json").read_text())["records"]
    nordic=private_records(now)
    # Registry listings whose ISIN was verified against their own FIGI (data/registry-isin-v1.json).
    from registry_isin import isin_map
    # They never override or collide with an existing mapping (same listing or same ISIN).
    taken_ids={r["listingId"] for r in fixed+nordic};taken_pairs={(r["isin"],r.get("currency")) for r in fixed+nordic}
    nordic=nordic+[{"listingId":i,"mic":r["registryMic"],"currency":CCY[r["registryMic"]],"isin":r["isin"]} for i,r in isin_map().items()
                   if r["registryMic"] in CCY and i not in taken_ids and (r["isin"],CCY[r["registryMic"]]) not in taken_pairs]
    targets,known=mapping(inv,fixed+nordic)
    url=args.url_file.read_text().strip()
    prior_targets=targets
    if args.validate_eod:
        targets=refresh_targets(known,targets,fixed,nordic,url,now)
    raw=acquire(url)
    print("CBOE_RECEIVED "+json.dumps({"bytes":len(raw),"targetMappings":len(targets)}),flush=True)
    try:
        from live_coverage_readback_n51 import load
        _,missing=load()
        if not missing<=set(known):raise ValueError("coverage inventory mismatch")
    except (ValueError,OSError):missing=None
    eod=[] if args.validate_eod else None
    withheld=set()
    result=review(raw,targets,known,now,missing,eod,withheld)
    del raw
    if args.validate_eod:
        print("CBOE_EXPANDED_ACCEPTANCE "+json.dumps({"eligibleExpandedListings":[r["listingId"] for r in eod if r["listingId"].startswith("grid:")],"expandedTargets":sum(r["id"].startswith("grid:") for r in inv),"date":result["tradeDate"]}),flush=True)
        from cboe_eod import snapshot
        eod=eligible_daily(eod,withheld)
        # London and SIX lines trade on the CHIX (UK) book, published as minute files only.
        try:
            from cboe_uk_eod import collect
            have={r['listingId'] for r in eod}
            eod+=[r for r in collect(url,inv,now) if r['listingId'] not in have]
        except Exception as exc:
            print('::warning::Cboe UK minute files unavailable '+type(exc).__name__)
        print('CBOE_REVIEWED_DAILY',sum(r['listingId'] in REVIEWED for r in eod))
        doc=snapshot(eod,now,url)
        print("CBOE_EOD_VALIDATED "+json.dumps({"rows":len(doc["rows"]),"date":doc["date"],"publication":False,"policy":doc["policy"]}),flush=True)
        if args.publish_eod:
            from cboe_eod import publish
            print("CBOE_EOD_CURRENT "+json.dumps(publish(doc,os.environ)),flush=True)
    if args.prior_url_file:
        prior_url=args.prior_url_file.read_text().strip()
        if prior_url:
            from expanded_price_recovery_n75 import parse,EXPANDED
            from live_coverage_readback_n51 import Audit
            # Reconcile the current expanded queue against the same reviewed inventory.
            try:
                with urlopen(Request(EXPANDED,headers={"User-Agent":"Nordl expanded coverage verifier","Cache-Control":"no-cache"}),timeout=20) as res:
                    if res.status!=200 or res.geturl()!=EXPANDED:raise ValueError("coverage HTTP response")
                    raw_coverage=res.read(1024*1024+1)
                if len(raw_coverage)>1024*1024:raise ValueError("coverage size")
                base=json.loads((ROOT/"data/listing-coverage-v1.json").read_text())
                expansion=json.loads((ROOT/"data/grid-listing-expansion-v1.json").read_text())
                report=parse(raw_coverage.decode(),base,expansion)
                live_missing={x["id"] for x in report["missing"]}
            except (OSError,ValueError):live_missing=None
            prior=[]
            prior_summary=review(acquire(prior_url),prior_targets,known,now,live_missing,prior)
            snapshot(prior,now,prior_url)
            print("CBOE_PRIOR_RECOVERY "+json.dumps(prior_candidates(eod,prior,withheld,live_missing,now),sort_keys=True),flush=True)
        else:
            print("CBOE_PRIOR_RECOVERY "+json.dumps({"available":False,"published":False,"reason":"No second official full-day file within existing expiry"}),flush=True)
    print("CBOE_DAILY_REVIEW "+json.dumps(result,sort_keys=True),flush=True)
    if not result["eligibleListings"]:raise ValueError("no eligible listing")
if __name__=="__main__":main()
