"""Stable reviewed cohort; one overwrite-only current SI-reported price snapshot."""
import argparse,json,os,re,time
from datetime import datetime,timezone,timedelta
from decimal import Decimal
from urllib.parse import urlencode
from lseg_nordic_daily_review_n75 import discover,targets_for,CCY
from lseg_nordic_eligible_n75 import eligible
from lseg_source_review_n75 import ROOT,API,read,safe_signed
from lseg_current_n75 import publish,SOURCE,SCOPE
from lseg_public_readback_n75 import fetch,Rows
KEY="lseg-nordic-current/v1/latest.json"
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
        for i in range(12):
            try:print("N75_TRADECHO_PUBLIC "+json.dumps(public_readback()),flush=True);return
            except (OSError,ValueError,TypeError,KeyError):
                if i==11:raise SystemExit("public Nordic readback unavailable")
                time.sleep(10)
    from aquis_daily_recovery import private_records
    now=datetime.now(timezone.utc)
    inv=json.loads((ROOT/"data/listing-coverage-v1.json").read_text())["records"]
    fixed=json.loads((ROOT/"scripts/nasdaq_official_csv_targets.json").read_text())["records"]
    config=json.loads((ROOT/"deploy/nasdaq-current/lseg-nordic-targets.json").read_text())
    if config["schemaVersion"]!=1:raise ValueError("cohort schema")
    targets=cohort(inv,fixed+private_records(now),config["listingIds"])
    day,name,key=discover(json.loads(read(API+"files",16*1024*1024)),now)["ECEU"]
    u=json.loads(read(API+"download?"+urlencode({"fileName":key}),65536))["result"]["preSignedUrl"]
    selected=[]
    report=eligible(read(safe_signed(u),64*1024*1024),targets,"ECEU",day,now,selected)
    doc=snapshot(selected,targets,inv,day,now)
    print("N75_TRADECHO_REVIEW "+json.dumps({"targets":len(targets),"eligible":len(doc["rows"]),"session":str(day),"blocked":len(report["blockedListings"]),"ambiguous":len(report["ambiguousListings"])}),flush=True)
    if a.publish_current:print("N75_TRADECHO_CURRENT "+json.dumps(publish(doc,os.environ,key=KEY)),flush=True)
if __name__=="__main__":
    try:main()
    except Exception as e:print("N75_TRADECHO_FAILURE "+type(e).__name__,flush=True);raise SystemExit(1)
