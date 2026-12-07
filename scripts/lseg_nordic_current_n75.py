"""Stable reviewed cohort; one overwrite-only current SI-reported price snapshot."""
import argparse,json,os,re,time
from datetime import datetime,timezone,timedelta
from decimal import Decimal
from urllib.parse import urlencode
from urllib.request import Request,build_opener
from lseg_nordic_daily_review_n75 import discover,targets_for,CCY
from lseg_nordic_eligible_n75 import eligible
from lseg_source_review_n75 import ROOT,API,read,safe_signed,NoRedirect
from lseg_current_n75 import publish,storage_client,SOURCE,SCOPE
from lseg_public_readback_n75 import fetch,Rows
KEY="lseg-nordic-current/v1/latest.json"
# Only locally defined, fixed validation categories are exported. Never log
# exception text from HTTP, storage, signed URLs, or external payloads.
FAILURE_REASONS=frozenset({"cohort","stable cohort identity missing","row scope","price","timestamp","prior size","prior length","prior scope","session regression","prior check time","duplicate prior identity","coverage","display contract","display mismatch","cohort schema","trusted publication only","unexpected source response","source size","empty source","compressed source exceeds limit","download host","unknown source","decompressed bounds","decompressed size limit","decompressed line limit","decompression limit","header","schema","trading system absent","missing price field absent","row bounds"})
STAGES=frozenset({"initialization","public_readback","identity","inventory","download_link","download","parse","snapshot","publication_guard","storage","prior_read","merge","publish"})
_stage="initialization"
def stage(name):
    global _stage
    if name not in STAGES:raise ValueError("invalid stage")
    _stage=name
def failure_metadata(exc,name):
    kind=type(exc).__name__
    if kind not in {"ValueError","TypeError","KeyError","HTTPError","URLError","TimeoutError","OSError","BadGzipFile","UnicodeDecodeError","ClientError","JSONDecodeError","Error","SystemExit"}:kind="other"
    return {"stage":name if name in STAGES else "unknown","type":kind,"reason":str(exc) if type(exc) is ValueError and str(exc) in FAILURE_REASONS else "unclassified"}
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
def cohort(inv,extra,ids):
    if not 1<=len(ids)<=30 or len(set(ids))!=len(ids):raise ValueError("cohort")
    targets=targets_for(inv,extra,set(ids))
    if set(targets.values())!=set(ids):raise ValueError("stable cohort identity missing")
    return targets
def snapshot(rows,targets,inv,session,now):
    known={r["id"]:r["mic"] for r in inv}
    seen=set()
    for r in rows:
        ident=r["listingId"];mic=known.get(ident)
        if ident in seen or targets.get((r["isin"],r["currency"]))!=ident or CCY.get(mic)!=r["currency"] or r["date"]!=str(session) or r["executionMic"]!="SINT" or r["publicationMic"]!="ECEU" or r["kind"]!="observed_si_reported_trade" or r["officialClose"] is not False:raise ValueError("row scope")
        if not re.fullmatch(r"\d{1,12}(?:\.\d{1,13})?",r["price"]) or Decimal(r["price"])<=0:raise ValueError("price")
        trade=datetime.fromisoformat(r["tradeTime"]);pub=datetime.fromisoformat(r["publicationTime"])
        if not trade<=pub<=now-timedelta(minutes=15) or now-trade>timedelta(days=4) or trade.date()!=session:raise ValueError("timestamp")
        seen.add(ident);r["mic"]=mic
    return {"schemaVersion":1,"source":"TRADEcho","sourceUrl":SOURCE,"scope":SCOPE,"checkedAt":now.isoformat(),"date":str(session),"rows":sorted(rows,key=lambda x:x["listingId"])}
def read_previous(client):
    from private_r2_archive import BUCKET
    try:obj=client.get_object(Bucket=BUCKET,Key=KEY)
    except Exception as e:
        if getattr(e,"response",{}).get("ResponseMetadata",{}).get("HTTPStatusCode")==404:return None
        raise
    body=obj["Body"]
    try:
        if not 0<obj["ContentLength"]<=16384:raise ValueError("prior size")
        raw=body.read(16385)
    finally:body.close()
    if len(raw)!=obj["ContentLength"]:raise ValueError("prior length")
    return json.loads(raw)
def merge_current(doc,prior,report,targets,inv,now):
    """Keep absent-only observations within existing four-day limit.
    Never restore a previously withheld row; every matched but ineligible
    identity is removed. No historical key or additional retention window.
    """
    if prior is None:return doc,0
    if prior.get("schemaVersion")!=1 or prior.get("source")!="TRADEcho" or prior.get("sourceUrl")!=SOURCE or prior.get("scope")!=SCOPE or not isinstance(prior.get("rows"),list) or len(prior["rows"])>30:raise ValueError("prior scope")
    from datetime import date
    prev_day=date.fromisoformat(prior["date"])
    new_day=date.fromisoformat(doc["date"])
    if prev_day>new_day:raise ValueError("session regression")
    checked=datetime.fromisoformat(prior["checkedAt"])
    if checked.tzinfo is None or checked>now:raise ValueError("prior check time")
    rows={r["listingId"]:r for r in doc["rows"]}
    matched=set(report["matchedListings"])|set(report["blockedListings"])|set(report["ambiguousListings"])
    # Require valid prior observations and reject duplicate prior identities.
    seen=set();retained=0
    for r in prior["rows"]:
        ident=r["listingId"]
        if ident in seen:raise ValueError("duplicate prior identity")
        seen.add(ident)
        if ident in rows or ident in matched or ident not in targets.values():continue
        try:
            day=date.fromisoformat(r["date"])
            if day>prev_day or now-datetime.fromisoformat(r["tradeTime"])>timedelta(days=4):continue
            if datetime.fromisoformat(r["publicationTime"])>checked-timedelta(minutes=15):continue
            valid=snapshot([dict(r)],targets,inv,day,now)["rows"][0]
        except (ValueError,TypeError,KeyError,ArithmeticError):continue
        rows[ident]=valid;retained+=1
    return {**doc,"rows":sorted(rows.values(),key=lambda r:r["listingId"])},retained
def public_readback():
    d=json.loads(fetch("/coverage-summary-v2"))
    sources=[r for r in d["sourceCounts"] if r["source"]=="TRADEcho"]
    if d["cohort"]!="expanded-research" or d["covered"]+d["remaining"]!=d["universe"] or len(sources)!=1 or not 1<=sources[0]["observations"]<=30:raise ValueError("coverage")
    h=fetch("/tradecho")
    if not all(s in h for s in ("TRADEcho EU","SINT","ECEU","not official close")):raise ValueError("display contract")
    p=Rows();p.feed(h);p.close()
    if p.n!=sources[0]["observations"]:raise ValueError("display mismatch")
    return {"nordicRows":p.n,"nordicExclusive":sources[0]["exclusive"],"covered":d["covered"],"universe":d["universe"],"remaining":d["remaining"],"publicWebsiteReadback":True}
def main():
    parser=argparse.ArgumentParser();parser.add_argument("--publish-current",action="store_true");parser.add_argument("--readback",action="store_true");a=parser.parse_args()
    if a.readback:
        stage("public_readback")
        for i in range(12):
            try:print("N75_TRADECHO_PUBLIC "+json.dumps(public_readback()),flush=True);return
            except (OSError,ValueError,TypeError,KeyError):
                if i==11:raise SystemExit("public Nordic readback unavailable")
                time.sleep(10)
    stage("identity")
    from aquis_daily_recovery import private_records
    now=datetime.now(timezone.utc)
    inv=json.loads((ROOT/"data/listing-coverage-v1.json").read_text())["records"]
    fixed=json.loads((ROOT/"scripts/nasdaq_official_csv_targets.json").read_text())["records"]
    config=json.loads((ROOT/"deploy/nasdaq-current/lseg-nordic-targets.json").read_text())
    if config["schemaVersion"]!=1:raise ValueError("cohort schema")
    targets=cohort(inv,fixed+private_records(now),config["listingIds"])
    stage("inventory")
    day,name,key=discover(json.loads(read(API+"files",16*1024*1024)),now)["ECEU"]
    stage("download_link")
    u=json.loads(read(API+"download?"+urlencode({"fileName":key}),65536))["result"]["preSignedUrl"]
    selected=[]
    stage("download")
    raw=read_eceu(u)
    print("N75_TRADECHO_DOWNLOAD "+json.dumps({"compressedBytes":len(raw),"limitBytes":ECEU_COMPRESSED_LIMIT}),flush=True)
    stage("parse")
    report=eligible(raw,targets,"ECEU",day,now,selected,max_decompressed_bytes=ECEU_DECOMPRESSED_LIMIT)
    stage("snapshot")
    doc=snapshot(selected,targets,inv,day,now)
    print("N75_TRADECHO_REVIEW "+json.dumps({"targets":len(targets),"eligible":len(doc["rows"]),"session":str(day),"blocked":len(report["blockedListings"]),"ambiguous":len(report["ambiguousListings"])}),flush=True)
    if a.publish_current:
        stage("publication_guard")
        if os.environ.get("GITHUB_REF")!="refs/heads/main" or os.environ.get("GITHUB_EVENT_NAME") not in {"push","schedule","workflow_dispatch"} or os.environ.get("STOCKWATCH_LSEG_DISABLED")=="true":raise ValueError("trusted publication only")
        stage("storage")
        client=storage_client(os.environ)
        stage("prior_read")
        prior=read_previous(client)
        stage("merge")
        doc,retained=merge_current(doc,prior,report,targets,inv,now)
        stage("publish")
        print("N75_TRADECHO_CURRENT "+json.dumps(publish(doc,os.environ,key=KEY,client=client)|{"retainedPrior":retained,"withheldMatched":len(set(report["matchedListings"])-set(report["eligibleListings"]))}),flush=True)
if __name__=="__main__":
    try:main()
    except Exception as e:print("N75_TRADECHO_FAILURE "+json.dumps(failure_metadata(e,_stage),sort_keys=True),flush=True);raise SystemExit(1)
