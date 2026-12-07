"""CF01u: project already-validated public health metrics into discovery metadata.
No network, secrets, source payloads, database writes or new schedule.
"""
import argparse,json,re
from datetime import datetime,timezone,timedelta
from pathlib import Path

# Counts are deliberately separate, not a sum of observations across projects.
SPECS=(
 ("stockwatch","sec-financial-facts","sec_index",("secFinancialFacts",),"financial_facts",None),
 ("stockwatch","news-archive","d1",("d1Articles",),"article_records",None),
 ("stockwatch","local-listing-inventory","coverage",("priced",),"dated_listings",None),
 ("crypto","market-observations","crypto_d1",("sentinelCrypto","crypto","marketObservations"),"market_observations",None),
 ("crypto","market-candles","crypto_d1",("sentinelCrypto","crypto","marketCandles"),"candles",None),
 ("crypto","mica-register","crypto_structured_dataset",("sentinelCrypto","crypto","micaRegisterEntries"),"register_entries",("sentinelCrypto","crypto","micaSourceDate")),
 ("sentinel","national-statistics","sentinel_structured_dataset",("sentinelCrypto","sentinel","nationalObservations"),"statistical_observations",("sentinelCrypto","sentinel","statisticsSourceUpdated")),
 ("sentinel","reporting-economies","sentinel_structured_dataset",("sentinelCrypto","sentinel","reportingEconomies"),"economies",("sentinelCrypto","sentinel","statisticsSourceUpdated")),
)
PROJECTS=("stockwatch","energy","crypto","sentinel","leivro")
def get(doc,path):
    for k in path:
        if not isinstance(doc,dict):return None
        doc=doc.get(k)
    return doc
def count(value):
    return value if type(value) is int and 0<=value<=1000000000 else None
def date(value,now):
    if not isinstance(value,str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",value):return None
    try:
        if datetime.strptime(value,"%Y-%m-%d").date()<=now.date():return value
    except ValueError:pass
    return None
def project(report,now=None):
    now=now or datetime.now(timezone.utc)
    if not isinstance(report,dict) or report.get("status") not in {"ok","degraded","critical"}:raise ValueError("report scope")
    stamp=datetime.fromisoformat(report["generated"].replace("Z","+00:00"))
    if stamp.tzinfo is None or not timedelta(minutes=-5)<=now-stamp<=timedelta(hours=3):raise ValueError("report age")
    metrics=report["metrics"]; checks=report["checks"]
    if not isinstance(metrics,dict) or not isinstance(checks,list) or len(checks)>512:raise ValueError("report schema")
    verified={}
    for c in checks:
        if not isinstance(c,dict) or not isinstance(c.get("id"),str) or type(c.get("ok")) is not bool:raise ValueError("check schema")
        ident=c["id"];verified[ident]=verified.get(ident,True) and c["ok"]
    rows=[]
    for owner,ident,check,path,unit,source_path in SPECS:
        n=count(get(metrics,path)) if verified.get(check) is True else None
        item={"project":owner,"id":ident,"unit":unit,"count":n,"status":"health_verified" if n is not None else "unverified",
            "evidenceCheck":check,"sourceDate":date(get(metrics,source_path),now) if source_path and n is not None else None,"historicalRange":None}
        if ident=="local-listing-inventory":
            denominator=count(metrics.get("listings"))
            missing=count(metrics.get("missingPrice"))
            if n is not None and (denominator is None or missing is None or n+missing!=denominator):
                item.update(count=None,status="unverified")
            item["universe"]=denominator if item["status"]=="health_verified" else None
            item["coverageScope"]="local_inventory_only_not_combined"
        if owner=="crypto" and ident in {"market-observations","market-candles"}:
            collector=get(metrics,("sentinelCrypto","crypto","marketCollector"))
            item["collectorState"]=collector if n is not None and collector in {"not-enabled","configured; schedule not verified"} else "unverified"
        rows.append(item)
    return {"schemaVersion":1,"scope":"internal_discovery_only","publicPublication":False,"healthCheckedAt":stamp.isoformat(),
       "healthReportStatus":report["status"],"projects":[{"id":k,"coverageStatus":"partially_verified" if any(r["project"]==k and r["status"]=="health_verified" for r in rows) else "live_dataset_counts_unverified"} for k in PROJECTS],
       "datasets":rows,"notice":"Counts and check time do not establish current market prices, historical range, independent source identity or reuse rights. No cross-dataset total."}
def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--report",default="production-health.json");a=parser.parse_args()
    raw=Path(a.report).read_bytes()
    if not 0<len(raw)<=524288:raise ValueError("report size")
    result=project(json.loads(raw))
    # Aggregate allowlist only; never reproduce source report, errors, paths or private values.
    print("CF01_LIVE_CATALOGUE "+json.dumps(result,sort_keys=True,separators=(",",":")),flush=True)
if __name__=="__main__":main()
