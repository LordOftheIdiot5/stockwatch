"""Verify the deployed aggregate JSON and HTML coverage contracts; no quote capture."""
import json
from datetime import datetime,timezone,timedelta
from urllib.request import Request,urlopen
from live_coverage_readback_n51 import URL,load
SUMMARY=URL+"-summary"
ORIGIN="https://stocks.nordl.dev"
def read():
    with urlopen(Request(SUMMARY,headers={"Origin":ORIGIN,"User-Agent":"Stockwatch deployment verifier","Cache-Control":"no-cache"}),timeout=15) as r:
        if r.status!=200 or r.geturl()!=SUMMARY or r.headers.get("Access-Control-Allow-Origin")!=ORIGIN or "no-store" not in r.headers.get("Cache-Control",""):raise ValueError("summary HTTP/CORS contract")
        raw=r.read(16385)
    if len(raw)>16384:raise ValueError("summary bound")
    d=json.loads(raw)
    if set(d)!={"schemaVersion","cohort","universe","covered","baseline","additional","remaining","checkedAt","sourceCounts"} or d["schemaVersion"]!=1 or d["cohort"]!="original-500":raise ValueError("summary schema")
    for k in ("universe","covered","baseline","additional","remaining"):
        if type(d[k]) is not int or not 0<=d[k]<=500:raise ValueError("count")
    if d["universe"]!=500 or d["covered"]!=d["baseline"]+d["additional"] or d["covered"]+d["remaining"]!=500:raise ValueError("reconciliation")
    stamp=datetime.fromisoformat(d["checkedAt"].replace("Z","+00:00"));now=datetime.now(timezone.utc)
    if not now-timedelta(minutes=15)<=stamp<=now+timedelta(minutes=2):raise ValueError("summary freshness")
    sources={x["source"] for x in d["sourceCounts"]}
    if not {"Nasdaq","Euronext","Aquis","Cboe"}<=sources<={"Nasdaq","Euronext","Aquis","Cboe","LSEG","TRADEcho","Marketstack"} or len(d["sourceCounts"])!=len(sources):raise ValueError("sources")
    for x in d["sourceCounts"]:
        if set(x)!={"source","observations","exclusive"} or not all(type(x[k]) is int and 0<=x[k]<=500 for k in ("observations","exclusive")) or x["exclusive"]>x["observations"]:raise ValueError("source counts")
    return d
def main():
    before=read();html,_=load();after=read()
    keys=("covered","baseline","additional","remaining","sourceCounts")
    if all(before[k]==after[k] for k in keys):
        if any(after[k]!=html[h] for k,h in (("covered","combined"),("baseline","baseline"),("additional","additional"),("remaining","remaining"))):raise ValueError("HTML/JSON mismatch")
        if sorted((x["source"],x["observations"],x["exclusive"]) for x in after["sourceCounts"])!=sorted((x[0],int(x[1]),int(x[3])) for x in html["sources"]):raise ValueError("HTML/JSON source mismatch")
        matched=True
    else:matched=False
    print("LIVE_COVERAGE_SUMMARY "+json.dumps({"summary":after,"stableHtmlMatch":matched}),flush=True)
    if not matched:raise ValueError("coverage changed during check; do not certify")
if __name__=="__main__":main()
