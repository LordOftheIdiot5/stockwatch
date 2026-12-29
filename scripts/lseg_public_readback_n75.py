"""Verify deployed current London observations and aggregate coverage without logging values."""
import json,re,time
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from html.parser import HTMLParser
BASE="https://stockwatch-nasdaq-display.gauchovidar.workers.dev"
class Rows(HTMLParser):
    def __init__(self):super().__init__();self.body=False;self.n=0
    def handle_starttag(self,tag,attrs):
        if tag=="tbody":self.body=True
        if tag=="tr" and self.body:self.n+=1
    def handle_endtag(self,tag):
        if tag=="tbody":self.body=False
def fetch(path):
    u=BASE+path
    with urlopen(Request(u,headers={"User-Agent":"Stockwatch London public verification","Cache-Control":"no-cache"}),timeout=15) as r:
        if r.status!=200 or r.geturl()!=u:raise ValueError("unexpected response")
        raw=r.read(1024*1024+1)
    if len(raw)>1024*1024:raise ValueError("response cap")
    return raw.decode()
def verify():
    d=json.loads(fetch("/coverage-summary-v2"))
    if d.get("schemaVersion")!=2 or d.get("cohort")!="expanded-research" or d["covered"]+d["remaining"]!=d["universe"]:raise ValueError("coverage schema")
    london=[r for r in d["sourceCounts"] if r["source"]=="LSEG"]
    if len(london)!=1 or not 1<=london[0]["observations"]<=6:raise ValueError("London coverage missing")
    html=fetch("/lseg")
    if not all(s in html for s in ("London Stock Exchange","Data delayed at least 15 minutes","not official close","LSEG public delayed market data")):raise ValueError("display contract")
    p=Rows();p.feed(html);p.close()
    if p.n!=london[0]["observations"]:raise ValueError("display/coverage mismatch")
    return {"londonRows":p.n,"londonExclusive":london[0]["exclusive"],"covered":d["covered"],"universe":d["universe"],"remaining":d["remaining"],"publicWebsiteReadback":True}
def validated_hold(env, now):
    from datetime import datetime,timedelta,date
    from lseg_eligible_trade_n75 import hold_receipt,expected_day
    proof = env.get("N75_LONDON_HOLD")
    if proof is None:
        return None
    _,_,stamp,session = proof.split("|")
    start,day = datetime.fromisoformat(stamp),date.fromisoformat(session)
    if (not timedelta(0)<=now-start<=timedelta(minutes=10)
            or expected_day(now)!=day or hold_receipt(env,start,day)!=proof):
        raise ValueError("stale or unrelated London hold")
    return {"session":session,"reason":"short_session_no_window","publicPublication":False,
            "publicWebsiteReadback":False,"publicationAccepted":False}


if __name__=="__main__":
    import os
    from datetime import datetime,timezone
    hold = validated_hold(os.environ,datetime.now(timezone.utc))
    if hold:
        print("N75_LSEG_READBACK_HELD "+json.dumps(hold),flush=True)
        raise SystemExit(0)
    for attempt in range(12):
        try:
            print("N75_LSEG_PUBLIC "+json.dumps(verify()),flush=True)
            break
        except (OSError,ValueError,KeyError,TypeError):
            if attempt==11:raise SystemExit("London public display or coverage unavailable after deployment checks")
            time.sleep(10)
