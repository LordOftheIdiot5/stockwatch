"""Daily Euronext last-trade research using the existing verified reference receipt.
No repeated OpenFIGI/ESMA discovery; no public quote export.
Private retention remains opt-in under the existing reviewed source scope.
"""
import argparse,json,os
from datetime import datetime,timezone
from collections import Counter
from euronext_price_stage import inspect
from expanded_euronext_coverage import joined
from esef_bulk_fundamentals import read_reference,iso_day
from exchange_identity import valid_isin
from private_r2_archive import configuration
from euronext_price_coverage import ROOT
RECEIPT_SHA="7bc75bf9146cef3d8b00bb28c354903a79724a027f4df58506df1db7523f3c3a"

def candidates_for_queue(queue,doc,today):
    age=(today-iso_day(doc["sourceDate"])).days
    if doc.get("group")!="euronext" or doc.get("source")!="ESMA FIRDS" or not 0<=age<=14:
        raise ValueError("reference scope or age")
    rows={r["id"]:r for r in queue["queues"]["euronext"]["records"]}
    if len(rows)!=len(queue["queues"]["euronext"]["records"]):
        raise ValueError("duplicate listing ID")
    out=[];seen=set()
    for c in doc["records"]:
        i=c["listingId"]
        if i in seen:raise ValueError("duplicate reference listing")
        seen.add(i)
        r=rows.get(i)
        if not r:continue
        if (r.get("mic")!=c.get("mic") or r.get("figi")!=c.get("figi")
            or not valid_isin(c.get("isin")) or c.get("status")!="exact_candidate_join"
            or c.get("reviewRequired") is not True or c.get("pricePublicationAllowed") is not False):
            raise ValueError("reference identity changed")
        if r.get("isin"):
            if r["isin"]!=c["isin"]:raise ValueError("reference ISIN conflict")
            continue
        out.append(c)
    joined(queue,out)
    return out

def main():
    import boto3
    from botocore.config import Config
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--retain-private",action="store_true")
    args=p.parse_args()
    if args.retain_private:
        from euronext_archive_preflight import check
        check("true",os.environ.get("STOCKWATCH_R2_RETENTION_APPROVED",""),os.environ.get("STOCKWATCH_EURONEXT_STAGE_RETENTION_APPROVED",""),os.environ.get("GITHUB_REF",""))
    account=configuration(os.environ,smoke_only=not args.retain_private)
    client=boto3.client("s3",endpoint_url=f"https://{account}.r2.cloudflarestorage.com",region_name="auto",
        aws_access_key_id=os.environ["STOCKWATCH_R2_ACCESS_KEY_ID"],aws_secret_access_key=os.environ["STOCKWATCH_R2_SECRET_ACCESS_KEY"],
        config=Config(signature_version="s3v4",connect_timeout=15,read_timeout=45,retries={"max_attempts":2}))
    doc=read_reference(client,"euronext",RECEIPT_SHA)
    queue=json.loads((ROOT/"data/price-source-queue-v1.json").read_text())
    ids=candidates_for_queue(queue,doc,datetime.now(timezone.utc).date())
    print("EURONEXT_DAILY_REFERENCE "+json.dumps({"referenceReadbackVerified":True,"newIdentityCandidates":len(ids),"sourceDate":doc["sourceDate"],"publicPublication":False}),flush=True)
    retain=None
    if args.retain_private:
        from euronext_last_trade_r2 import archive_live
        retain=archive_live
    result=inspect(queue,ids,retain=retain,latest_only=True)
    if not result["ephemeralDatedObservations"]:raise ValueError("no daily observations")
if __name__=="__main__":
    try:main()
    except Exception as e:
        print("EURONEXT_DAILY_FAILED "+type(e).__name__,flush=True)
        raise SystemExit(1) from None
