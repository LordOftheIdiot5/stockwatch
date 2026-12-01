"""Publish current Nasdaq delayed on-book observations as HTML only in Pages artifact.
No price history, repository price commits, raw archive or paid redistribution.
"""
import argparse,gzip,html,io,json,re,time
from collections import defaultdict,Counter
from datetime import datetime,timezone,timedelta
from decimal import Decimal
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError,URLError
from urllib.parse import urlparse

ROOT=Path(__file__).resolve().parents[1]
HOST="api.nasdaq.com"
BASE="https://"+HOST+"/api/nordic/"
SCREENER=BASE+"screener/shares?category=MAIN_MARKET&tableonly=true&page=1&size=1000&segment=LARGE_CAP&segment=MID_CAP&segment=SPAC&segment=SMALL_CAP&lang=en"
MIC_CCY={"XSTO":"SEK","XCSE":"DKK","XHEL":"EUR"}
DELAY=timedelta(minutes=15)
AGE=timedelta(hours=48)
MAX_BYTES=24*1024*1024
MAX_ROWS=75000
MAX_TARGETS=25
# Reference identifiers from official Nasdaq main-market screener, 2026-12-01.
# No price values retained here; each trade still has to confirm exact identity.
FIXED={
    "ref:XSTO:ABB": ("TX291","CH0012221716","ABB","XSTO","SEK"),
    "ref:XSTO:ALFA": ("TX364","SE0000695876","ALFA","XSTO","SEK"),
    "ref:XSTO:EPI A": ("TX2734144","SE0015658109","EPI A","XSTO","SEK"),
    "ref:XSTO:EPI B": ("TX2734146","SE0015658117","EPI B","XSTO","SEK"),
    "ref:XSTO:HEXA B": ("TX119","SE0015961909","HEXA B","XSTO","SEK"),
    "ref:XSTO:HM B": ("TX202","SE0000106270","HM B","XSTO","SEK"),
    "ref:XSTO:SWED A": ("TX70","SE0000242455","SWED A","XSTO","SEK"),
    "ref:XSTO:SEB A": ("TX86","SE0000148884","SEB A","XSTO","SEK"),
    "ref:XSTO:SEB C": ("TX87","SE0000120784","SEB C","XSTO","SEK"),
    "ref:XSTO:SHB A": ("TX95","SE0007100599","SHB A","XSTO","SEK"),
    "ref:XSTO:SHB B": ("TX96","SE0007100607","SHB B","XSTO","SEK"),
    "ref:XSTO:EQT": ("TX3166736","SE0012853455","EQT","XSTO","SEK"),
    "ref:XCSE:DANSKE": ("TX2179","DK0010274414","DANSKE","XCSE","DKK"),
    "ref:XCSE:CARL B": ("TX2184","DK0010181759","CARL B","XCSE","DKK"),
    "ref:XCSE:COLO B": ("TX2198","DK0060448595","COLO B","XCSE","DKK"),
    "ref:XCSE:NSIS B": ("TX2376","DK0060336014","NSIS B","XCSE","DKK"),
    "ref:XHEL:NOKIA": ("TX50063","FI0009000681","NOKIA","XHEL","EUR"),
    "ref:XHEL:NESTE": ("TX82046","FI0009013296","NESTE","XHEL","EUR"),
    "ref:XHEL:FORTUM": ("TX50028","FI0009007132","FORTUM","XHEL","EUR"),
    "ref:XHEL:WRT1V": ("TX50138","FI0009003727","WRT1V","XHEL","EUR"),
    "ref:XHEL:UPM": ("TX50131","FI4000603337","UPM","XHEL","EUR"),
    "ref:XHEL:STERV": ("TX50107","FI0009005961","STERV","XHEL","EUR"),
    "ref:XHEL:SAMPO": ("TX50094","FI4000552500","SAMPO","XHEL","EUR"),
    "ref:XHEL:NDA FI": ("TX50060","FI4000297767","NDA FI","XHEL","EUR"),
}
FLAG="12-------PH---"
PAGE="nasdaq-delayed.html"

def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))

def valid_isin(s):
    if not isinstance(s,str) or not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]",s):return False
    digits="".join(str(ord(c)-55) if c.isalpha() else c for c in s)
    return sum((int(c)*2-9 if int(c)*2>9 else int(c)*2) if i%2 else int(c) for i,c in enumerate(reversed(digits)))%10==0

def check_policy(root):
    sources=read_json(root/"scripts/source_entitlements_v102.json")["sources"]
    policy=next(x for x in sources if x["id"]=="nasdaq_nordic_delayed_regulatory")["scopedPilot"]
    if not (policy.get("use")=="free_human_readable_website_display_only" and
            policy.get("minimumPublicationDelayMinutes")==15 and
            policy.get("requiredLabel")=="Data Delayed 15 minutes" and
            policy.get("activationPending") is False and
            all(policy.get(k) is False for k in ("paidAccess","rawFileRedistribution","historicalArchive","derivedValueAddedServices","commercialExport"))):
        raise ValueError("Scoped Nasdaq display policy is not active")

def fetch_json(url):
    if urlparse(url).scheme!="https" or urlparse(url).netloc!=HOST:raise ValueError("Unexpected source")
    req=Request(url,headers={"User-Agent":"StockwatchResearch/1.0 (+https://stocks.nordl.dev/)","Accept":"application/json","Accept-Encoding":"gzip"})
    with urlopen(req,timeout=22) as res:
        if res.geturl()!=url:raise ValueError("Unexpected redirect")
        raw=res.read(MAX_BYTES+1)
        encoding=res.headers.get("Content-Encoding","").lower()
    if len(raw)>MAX_BYTES:raise ValueError("Source response exceeds limit")
    if encoding=="gzip":
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
            raw=stream.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES:raise ValueError("Decompressed response exceeds limit")
    elif encoding not in ("","identity"):raise ValueError("Unexpected response encoding")
    obj=json.loads(raw)
    if obj.get("status",{}).get("rCode")!=200:raise ValueError("Source response not successful")
    return obj

def stamp(s):
    if not isinstance(s,str) or "T" not in s:raise ValueError("Invalid timestamp")
    x=datetime.fromisoformat(s.replace("Z","+00:00"))
    if x.tzinfo is None:raise ValueError("Missing timezone")
    return x.astimezone(timezone.utc)

def decimal(s):
    if not isinstance(s,str) or len(s)>32 or not re.fullmatch(r"(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?",s):raise ValueError("Invalid decimal")
    x=Decimal(s.replace(",",""))
    if not x.is_finite() or not 0<x<=Decimal("1000000000000"):raise ValueError("Invalid numeric range")
    return x

def targets(root,screener):
    inventory=read_json(root/"data/listing-coverage-v1.json")["records"]
    ref={ "ref:"+r["id"]:r for r in read_json(root/"data/research-targets.json")["targets"]}
    source=defaultdict(set)
    if screener is not None:
        data=screener["data"]
        listings=data["instrumentListing"]["rows"]
        if not isinstance(listings,list) or len(listings)>1000 or data["pagination"]["total"]!=len(listings):raise ValueError("Incomplete screener")
        for r in listings:
            oid=r.get("orderbookId");isin=r.get("isin");sym=r.get("symbol");ccy=r.get("currency")
            if r.get("assetClass")=="SHARES" and isinstance(oid,str) and re.fullmatch(r"[A-Z0-9]{2,20}",oid) and valid_isin(isin) and isinstance(sym,str) and ccy in MIC_CCY.values():
                source[(sym,ccy)].add((oid,isin))
    out=[]
    for r in inventory:
        ident=r["id"]
        target=ref.get(ident)
        if r.get("priceStatus")!="missing" or not target or target.get("mic") not in MIC_CCY:continue
        mic=target["mic"];ccy=MIC_CCY[mic];sym=target["symbol"]
        if r.get("mic")!=mic or r.get("name")!=target["name"]:continue
        known=r.get("isin") or target.get("isin")
        matches=source[(sym,ccy)]
        if ident in FIXED:
            oid,isin,symbol,m,c=FIXED[ident]
            if (symbol,m,c)!=(sym,mic,ccy) or (matches and matches!={(oid,isin)}):continue
        elif len(matches)==1:
            oid,isin=next(iter(matches))
        else:continue
        if known and known!=isin:continue
        out.append({"id":ident,"name":r["name"],"symbol":sym,"mic":mic,"currency":ccy,"isin":isin,"orderbook":oid})
    # Never attach the same source identity to more than one target.
    freq=Counter((r["isin"],r["mic"]) for r in out)
    return sorted((r for r in out if freq[(r["isin"],r["mic"])]==1),
                  key=lambda r:(r["id"] not in ("ref:XHEL:NOKIA","ref:XSTO:ABB"),r["id"]))[:MAX_TARGETS]

def trade_url(target):
    return BASE+"instruments/"+target["orderbook"]+"/trades?type=INTRADAY&assetClass=SHARES&lang=en"

def select(obj,target,now):
    # Source symbol + currency are discovery only; trade rows confirm exact MIC
    # and ISIN. Only observed regular on-book monetary trades, not official close.
    source_time=stamp(obj["status"]["timestamp"])
    if source_time>now+timedelta(minutes=2) or now-source_time>AGE:return None
    clock=min(now,source_time)
    rows=obj["data"]["trades"]["rows"]
    if not isinstance(rows,list) or len(rows)>MAX_ROWS:raise ValueError("Trade row limit")
    valid={};invalid=set()
    for r in rows:
        if (r.get("isin"),r.get("publicationVenue"),r.get("ccy"),r.get("name"))!=(target["isin"],target["mic"],target["currency"],target["symbol"]):continue
        tid=r.get("txnIdCode")
        if not isinstance(tid,str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,120}",tid):continue
        if r.get("cancelled") not in ("","false","False",False):
            invalid.add(tid);continue
        if r.get("orderbook")!="On" or r.get("executionVenue")!=target["mic"] or r.get("priceNotation")!="MONE" or r.get("mmtFlag")!=FLAG:continue
        try:
            trade=stamp(r["executionTime"]);pub=stamp(r["publicationTime"])
            if not trade<=pub<=clock-DELAY or clock-trade>AGE:continue
            price=decimal(r["price"]);quantity=decimal(r["volume"])
            signature=(trade,pub,price,quantity)
        except (ValueError,TypeError,KeyError,ArithmeticError):continue
        if tid in valid and valid[tid]!=signature:invalid.add(tid)
        valid[tid]=signature
    eligible=[v for k,v in valid.items() if k not in invalid]
    if not eligible:return None
    # Multiple prices at identical reported time: do not infer exchange ordering.
    for t in sorted({v[0] for v in eligible},reverse=True):
        same=[v for v in eligible if v[0]==t]
        if len({v[2] for v in same})!=1:continue
        v=max(same,key=lambda x:x[1])
        return {**target,"price":format(v[2],"f"),"tradeTime":v[0].isoformat(),"publicationTime":v[1].isoformat(),"observedAt":source_time.isoformat()}
    return None

def collect(root=ROOT,fetch=fetch_json,clock=lambda:datetime.now(timezone.utc),pause=time.sleep):
    check_policy(root)
    counts=Counter()
    # Fetch known exact instrument trades directly. The screener is not a
    # prerequisite for publishing mapped targets and provides no trade time.
    work=targets(root,None)
    result=[];failures=0;started=time.monotonic()
    counts["targets"]=len(work)
    for t in work:
        if time.monotonic()-started>100 or failures>=3:break
        try:
            r=select(fetch(trade_url(t)),t,clock())
            if r:result.append(r)
            else:counts["no_eligible_trade"]+=1
            failures=0
        except HTTPError as exc:
            counts["source_http_error"]+=1;failures+=1
            if exc.code in (401,403,429):break
        except (ValueError,KeyError,TypeError,OSError,TimeoutError,URLError) as exc:
            counts["source_unavailable"]+=1;failures+=1
            reason=type(exc.reason).__name__ if isinstance(exc,URLError) else type(exc).__name__
            counts["error_"+reason]+=1
        pause(0.5)
    counts["published"]=len(result)
    return result,dict(counts)

def render(template,rows,now):
    esc=lambda s:html.escape(str(s),quote=True)
    records=[]
    for r in rows:
        source=trade_url(r)
        records.append("<tr><th scope=\"row\">"+esc(r["name"])+"</th><td>"+esc(r["mic"])+"</td><td class=\"price\">"+esc(r["price"])+" "+esc(r["currency"])+"</td><td><time datetime=\""+esc(r["tradeTime"])+"\">"+esc(r["tradeTime"].replace("T"," ")[:19])+" UTC</time></td><td><a href=\""+esc(source)+"\" rel=\"noopener noreferrer\">Nasdaq</a></td></tr>")
    body="".join(records) or '<tr><td colspan="5">No eligible delayed trades were available at this refresh. Existing Stockwatch prices are unaffected.</td></tr>'
    for token,value in {"<!--NASDAQ_ROWS-->":body,"<!--NASDAQ_COUNT-->":str(len(rows)),"<!--NASDAQ_CHECKED-->":esc(now.isoformat())}.items():
        if template.count(token)!=1:raise ValueError("Unexpected template")
        template=template.replace(token,value)
    return template

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--out",type=Path,required=True);p.add_argument("--require-prices",action="store_true");a=p.parse_args()
    out=a.out.resolve()
    if ROOT==out or ROOT in out.parents or not (out/PAGE).is_file() or not (out/".nojekyll").is_file():raise ValueError("Isolated Pages artifact required")
    rows,counts=collect()
    template=(ROOT/PAGE).read_text(encoding="utf-8")
    (out/PAGE).write_text(render(template,rows,datetime.now(timezone.utc)),encoding="utf-8")
    print("NASDAQ_PUBLIC_DISPLAY "+json.dumps(counts,sort_keys=True),flush=True)
    if a.require_prices and not rows:raise SystemExit("No actual Nasdaq observations retrieved")
if __name__=="__main__":main()
