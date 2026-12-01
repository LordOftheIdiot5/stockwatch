"""Guard the existing Nasdaq Worker deployments and verify the live display.

No credential reads, data export, KV writes, browser invocation or deployment.
"""
import argparse
from pathlib import Path
import re
import tomllib
from urllib.request import Request, urlopen
from urllib.error import HTTPError

ROOT=Path(__file__).resolve().parents[1]
KV="6950c351f37445bdb26ad854422a4573"
BUCKET="stockwatch-private-market-history"
DISPLAY="https://stockwatch-nasdaq-display.gauchovidar.workers.dev"

def require(condition,message):
    if not condition:
        raise ValueError(message)

def validate(collector,display):
    for config,name,entry in (
        (collector,"stockwatch-nasdaq-cloud-collector","worker.mjs"),
        (display,"stockwatch-nasdaq-display","current-worker.mjs")
    ):
        require(config.get("name")==name,"unexpected Worker name")
        require(config.get("main")==entry,"unexpected entry point")
        require(config.get("kv_namespaces")==[{"binding":"NASDAQ_CURRENT","id":KV}],"unexpected KV binding")
        require(config.get("r2_buckets")==[{"binding":"REFERENCES","bucket_name":BUCKET}],"unexpected reference binding")
        require(config.get("preview_urls") is False,"preview URLs must remain disabled")
        require(not config.get("routes") and not config.get("route"),"unexpected public route")
        require(not config.get("triggers",{}).get("crons"),"no independent cron allowed")
        require(not config.get("env"),"unexpected deployment environment")
    require(collector.get("workers_dev") is False,"collector must remain private")
    require(collector.get("browser")=={"binding":"BROWSER"},"unexpected browser binding")
    require(display.get("workers_dev") is True,"existing display must remain available")
    require(not display.get("browser"),"display must not invoke Browser Run")

def verify_body(status,body):
    require(status in (200,503),"unexpected display HTTP status")
    require("Stockwatch Nordic delayed prices" in body,"unexpected page")
    require("Data Delayed 15 minutes" in body,"delay attribution missing")
    require("Combined dated listing coverage:" in body,"coverage contract missing")
    require("no raw data or history" in body,"publication scope missing")
    m=re.search(r"(\d+) eligible observations",body)
    require(m is not None,"observation count missing")
    n=int(m.group(1))
    require((status==200 and n>0) or (status==503 and n==0),"inconsistent status/count")
    return n

def live():
    try:
        response=urlopen(Request(DISPLAY+"/",headers={"User-Agent":"Stockwatch deployment verifier","Cache-Control":"no-cache"}),timeout=15)
    except HTTPError as exc:
        response=exc
    with response:
        require(response.geturl()==DISPLAY+"/","unexpected redirect")
        raw=response.read(1024*1024+1)
        require(len(raw)<=1024*1024,"display response exceeds limit")
        n=verify_body(response.code,raw.decode("utf-8"))
        print(f"Display HTTP {response.code}; {n} eligible observations. Deployment check only, not a fresh collection proof.")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live-display",action="store_true")
    args=parser.parse_args()
    if args.live_display:
        live()
    else:
        configs=[tomllib.loads((ROOT/path).read_text(encoding="utf-8")) for path in
                 ("deploy/nasdaq-cloud/wrangler.toml","deploy/nasdaq-current/wrangler.toml")]
        validate(*configs)
        print("Existing Worker names, bindings, private collector and zero independent cron verified.")

if __name__=="__main__":
    main()
