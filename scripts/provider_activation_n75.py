"""Read-only provider activation checks, no quotes or credentials in logs."""
import json, os, math
from datetime import datetime, timezone, timedelta
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.parse import urlencode
from urllib.error import HTTPError
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None
def request(url,headers=None,data=None):
    req=Request(url,headers={"Accept":"application/json","User-Agent":"Nordl Stockwatch provider check",**(headers or {})},data=json.dumps(data).encode() if data is not None else None)
    with build_opener(NoRedirect()).open(req,timeout=20) as res:
        raw=res.read(1000001)
    if len(raw)>1000000:raise ValueError("response too large")
    return json.loads(raw)
def figi(fetch=request):
    key=os.environ.get("STOCKWATCH_OPENFIGI_KEY","").strip()
    headers={"Content-Type":"application/json"}
    if key:headers["X-OPENFIGI-APIKEY"]=key
    data=fetch("https://api.openfigi.com/v3/mapping",headers,[{"idType":"ID_BB_GLOBAL","idValue":"BBG000B9XRY4"},{"idType":"ID_ISIN","idValue":"US0378331005","micCode":"XNAS","currency":"USD"}])
    if not isinstance(data,list) or len(data)!=2 or any(not isinstance(x,dict) for x in data):raise ValueError("mapping schema")
    if any("error" in x for x in data):return {"status":"api-error","credentialConfigured":bool(key)}
    rows=data[0].get("data",[])
    exact=any(r.get("ticker")=="AAPL" and r.get("figi")=="BBG000B9XRY4" for r in rows)
    return {"status":"verified" if exact else "unmatched","credentialConfigured":bool(key),"dnsApiReachable":True,"venueSpecificIsinMatched":any(r.get("ticker")=="AAPL" and r.get("figi") for r in data[1].get("data",[]))}
def alpaca(fetch=request):
    key=os.environ.get("ALPACA_API_KEY","").strip()
    secret=os.environ.get("ALPACA_API_SECRET","").strip()
    if not key or not secret:return {"status":"credentials-required"}
    symbols=["AAPL","MSFT"]
    url="https://data.alpaca.markets/v2/stocks/trades/latest?"+urlencode({"symbols":",".join(symbols),"feed":"iex"})
    doc=fetch(url,{"APCA-API-KEY-ID":key,"APCA-API-SECRET-KEY":secret})
    trades=doc.get("trades")
    if not isinstance(trades,dict) or set(trades)-set(symbols):raise ValueError("trade schema")
    now=datetime.now(timezone.utc); valid=0
    for v in trades.values():
        p=v.get("p");t=datetime.fromisoformat(v["t"].replace("Z","+00:00"))
        if type(p) in (float,int) and math.isfinite(p) and p>0 and now-timedelta(days=4)<=t<=now+timedelta(minutes=1):valid+=1
    return {"status":"verified" if valid==len(symbols) else "partial","validObservations":valid,"requested":len(symbols),"feed":"iex","publicationApproved":False}
def main():
    report={}
    for name,fn in (("openfigi",figi),("alpaca",alpaca)):
        try:report[name]=fn()
        except HTTPError as e:report[name]={"status":"http-error","http":e.code}
        except Exception:report[name]={"status":"unavailable"}
    print("N75_PROVIDER_STATUS "+json.dumps(report),flush=True)
    if report["openfigi"]["status"]!="verified":raise SystemExit(1)
if __name__=="__main__":main()
