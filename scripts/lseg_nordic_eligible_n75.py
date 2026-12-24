"""Select last eligible observed Nordic trades, retaining execution provenance.
Read-only review. Do not equate reported trades with official primary closes.
"""
import csv,gzip,io,json,re
from collections import Counter,defaultdict
from datetime import datetime,timezone,timedelta
from decimal import Decimal
from urllib.parse import urlencode
from urllib.error import HTTPError
from urllib.request import Request,build_opener
from lseg_nordic_daily_review_n75 import discover,targets_for,CCY
from lseg_source_review_n75 import ROOT,API,read,safe_signed,positive_price,NoRedirect
from lseg_eligible_trade_n75 import timestamp
ALLOWED={"TGHE":{"TQEX","TQEA","TQEM"},"ECEU":{"SINT"}}
# ECEU daily archive only; all discovery and other source limits unchanged.
# ECEU current archive only: streamed decompression, 4M row ceiling unchanged.
ECEU_COMPRESSED_LIMIT=128*1024*1024
ECEU_DECOMPRESSED_LIMIT=1024*1024*1024
def read_eceu(url,limit=ECEU_COMPRESSED_LIMIT,*,opener=None):
    url=safe_signed(url)
    opener=opener or build_opener(NoRedirect())
    with opener.open(Request(url,headers={"User-Agent":"Nordl Stockwatch source review (+https://stocks.nordl.dev/)","Accept-Encoding":"identity"}),timeout=30) as r:
        if r.status!=200 or r.geturl()!=url:raise ValueError("unexpected source response")
        raw=r.read(limit+1)
    if not raw:raise ValueError("empty source")
    if len(raw)>limit:raise ValueError("compressed source exceeds limit")
    return raw
def eligible(raw,targets,venue,session,now,selected_rows=None,*,max_decompressed_bytes=512*1024*1024):
    if venue not in ALLOWED:raise ValueError("unknown source")
    if not 1<=max_decompressed_bytes<=1024*1024*1024:raise ValueError("decompression limit")
    counts=Counter();trades={};blocked=set();metadata=Counter();matched=set()
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as z:
        def lines():
            size=0
            for line in z:
                size+=len(line)
                if size>max_decompressed_bytes:raise ValueError("decompressed size limit")
                if len(line)>32768:raise ValueError("decompressed line limit")
                yield line.decode("utf-8-sig")
        reader=csv.DictReader(lines(),delimiter=";",strict=True)
        if not reader.fieldnames:raise ValueError("header")
        norm={re.sub(r"[^a-z0-9]","",x.lower()):x for x in reader.fieldnames}
        required={"instrumentidentificationcode","price","pricecurrency","pricenotation","quantity","tradingdateandtime","publicationdateandtime","transactionidentificationcode","venueofexecution","venueofpublication","flags"}
        if len(norm)!=len(reader.fieldnames) or not required<=norm.keys():raise ValueError("schema")
        if venue=="TGHE" and "tradingsystems" not in norm:raise ValueError("trading system absent")
        if venue=="ECEU" and "missingprice" not in norm:raise ValueError("missing price field absent")
        for r in reader:
            counts["rows"]+=1
            if counts["rows"]>4000000 or None in r or any(v is None for v in r.values()):raise ValueError("row bounds")
            def get(k):return r[norm[k]].strip()
            ident=targets.get((get("instrumentidentificationcode"),get("pricecurrency")))
            if not ident:continue
            counts["matched"]+=1;matched.add(ident)
            mic=get("venueofexecution");publication=get("venueofpublication")
            flags={x.strip() for x in get("flags").split(",") if x.strip()}
            system=get("tradingsystems") if venue=="TGHE" else "APA"
            notation=get("pricenotation")
            missing=get("missingprice") if venue=="ECEU" else ""
            for k,v in (("execution",mic),("publication",publication),("system",system),("notation",notation),("missingPrice",missing)):
                metadata[k+":"+ (v if re.fullmatch(r"[A-Za-z0-9_-]{1,24}",v) else "blank" if not v else "other")]+=1
            if flags&{"CANC","AMND"}:blocked.add(ident);counts["corrections"]+=1;continue
            if mic not in ALLOWED[venue] or publication not in ({"TQEX","TQEA","TQEM","TGHE"} if venue=="TGHE" else {"ECEU"}):
                counts["venueExcluded"]+=1;continue
            # Deliberately exclude reference-price, benchmark, special and deferred trades.
            if flags-{"ALGO"}:counts["flagExcluded"]+=1;continue
            # Only continuous order-book executions on lit TQEX and ordinary SI
            # transactions as reported by the APA; keep these separate.
            if venue=="TGHE" and (mic!="TQEX" or system not in {"CLOB"}):counts["systemExcluded"]+=1;continue
            if notation!="MONE" or missing:counts["notationExcluded"]+=1;continue
            tid=get("transactionidentificationcode")
            if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,100}",tid):blocked.add(ident);counts["invalidId"]+=1;continue
            try:
                trade=timestamp(get("tradingdateandtime"));pub=timestamp(get("publicationdateandtime"))
                if trade.date()!=session or not trade<=pub<=now-timedelta(minutes=15):raise ValueError("time")
                if not positive_price(get("price")) or not positive_price(get("quantity")):raise ValueError("number")
                val=(trade,pub,Decimal(get("price")),mic,publication)
            except (ValueError,ArithmeticError):counts["invalidValue"]+=1;continue
            key=(ident,mic,tid)
            if key in trades and trades[key]!=val:blocked.add(ident);counts["conflicts"]+=1;continue
            trades[key]=val
    by=defaultdict(list)
    for (i,_,_),v in trades.items():
        if i not in blocked:by[i].append(v)
    selected=[];ambiguous=[]
    for i,rs in by.items():
        latest=max(v[0] for v in rs);last=[v for v in rs if v[0]==latest]
        if len({v[2] for v in last})!=1:ambiguous.append(i);continue
        selected.append(i)
        if selected_rows is not None:
            trade,pub,value,mic,publication=max(last,key=lambda v:v[1])
            isin,ccy=next(k for k,ident in targets.items() if ident==i)
            selected_rows.append({"listingId":i,"isin":isin,"currency":ccy,"price":format(value,"f"),"date":str(session),"tradeTime":trade.isoformat(),"publicationTime":pub.isoformat(),"executionMic":mic,"publicationMic":publication,"kind":"observed_si_reported_trade","officialClose":False})
    return {"source":venue,"session":str(session),"counts":dict(counts),"metadata":dict(metadata),"matchedListings":sorted(matched),"eligibleListings":sorted(selected),"blockedListings":sorted(blocked),"ambiguousListings":sorted(ambiguous),"officialClose":False,"publicPublication":False}
def main():
    from live_coverage_readback_n51 import load
    from aquis_daily_recovery import private_records
    now=datetime.now(timezone.utc)
    _,missing=load()
    inv=json.loads((ROOT/"data/listing-coverage-v1.json").read_text())["records"]
    fixed=json.loads((ROOT/"scripts/nasdaq_official_csv_targets.json").read_text())["records"]
    targets=targets_for(inv,fixed+private_records(now),missing)
    offered=discover(json.loads(read(API+"files",16*1024*1024)),now)
    reports=[]
    for venue,(session,name,key) in offered.items():
        stage="download_link"
        try:
            u=json.loads(read(API+"download?"+urlencode({"fileName":key}),65536))["result"]["preSignedUrl"]
            stage="download"
            raw=read_eceu(u) if venue=="ECEU" else read(safe_signed(u),64*1024*1024)
            print("N75_NORDIC_DOWNLOAD "+json.dumps({"source":venue,"compressedBytes":len(raw)}),flush=True)
            stage="parse"
            reports.append(eligible(raw,targets,venue,session,now,max_decompressed_bytes=ECEU_DECOMPRESSED_LIMIT if venue=="ECEU" else 512*1024*1024))
        except (ValueError,OSError,HTTPError) as e:
            allowed={"source size","empty source","compressed source exceeds limit","decompressed size limit","decompressed line limit","row bounds","schema","download host","unexpected source response"}
            print("N75_NORDIC_STAGE_FAILURE "+json.dumps({"source":venue,"stage":stage,"type":type(e).__name__,"reason":str(e) if type(e) is ValueError and str(e) in allowed else "unclassified"}),flush=True)
            raise
    print("N75_NORDIC_ELIGIBLE "+json.dumps({"targets":len(targets),"reports":reports,"eligibleUnique":len(set(x for r in reports for x in r["eligibleListings"])),"published":False}),flush=True)
if __name__=="__main__":
    try:main()
    except HTTPError as e:print("N75_NORDIC_HTTP "+str(e.code),flush=True);raise SystemExit(1)
    except Exception as e:print("N75_NORDIC_FAILURE "+type(e).__name__,flush=True);raise SystemExit(1)
