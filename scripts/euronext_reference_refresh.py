"""Renew the existing Euronext exact-identity reference; no public mapping export."""
import hashlib,json,os,re
from datetime import datetime,timezone
from listing_identity_batch import run,ROOT
from esef_bulk_fundamentals import read_reference,iso_day
from nasdaq_reference_rollout import get
from private_r2_archive import BUCKET,configuration
POINTER="listing-identity/v1/current/euronext.json"
KEY=re.compile(r"listing-identity/v1/receipts/([a-f0-9]{64})\.json")
def read_pointer(client):
    try:obj=client.get_object(Bucket=BUCKET,Key=POINTER)
    except Exception as exc:
        if getattr(exc,"response",{}).get("ResponseMetadata",{}).get("HTTPStatusCode")==404:return None
        raise
    body=obj["Body"]
    try:
        if not 0<obj["ContentLength"]<=4096:raise ValueError("pointer bound")
        raw=body.read(4097)
    finally:body.close()
    if len(raw)!=obj["ContentLength"]:raise ValueError("pointer size")
    p=json.loads(raw)
    if set(p)!={"schemaVersion","group","receiptKey","sourceDate","mappingObservedAt"} or p["schemaVersion"]!=1 or p["group"]!="euronext" or not KEY.fullmatch(p["receiptKey"]):raise ValueError("pointer scope")
    iso_day(p["sourceDate"]);stamp=datetime.fromisoformat(p["mappingObservedAt"])
    if stamp.tzinfo is None:raise ValueError("pointer time")
    return p
def current_reference(client,pinned,now):
    p=read_pointer(client)
    if p is None:return read_reference(client,"euronext",pinned)
    meta=json.loads(get(client,p["receiptKey"],KEY.fullmatch(p["receiptKey"]).group(1)))
    if meta.get("sourceDate")!=p["sourceDate"] or meta.get("mappingObservedAt")!=p["mappingObservedAt"]:raise ValueError("pointer/receipt mismatch")
    if not 0<=(now.date()-iso_day(p["sourceDate"])).days<=14 or datetime.fromisoformat(p["mappingObservedAt"])>now:raise ValueError("stale reference")
    return read_reference(client,"euronext",KEY.fullmatch(p["receiptKey"]).group(1))
def review(queue,prior,candidates,today):
    from euronext_daily_receipt import candidates_for_queue
    admitted=candidates_for_queue(queue,{"group":"euronext","source":"ESMA FIRDS","sourceDate":today.isoformat(),"records":candidates},today)
    relevant={r["id"] for r in queue["queues"]["euronext"]["records"] if not r.get("isin")}
    old={x["listingId"]:(x["isin"],x["mic"],x["figi"]) for x in prior["records"] if x["listingId"] in relevant}
    new={x["listingId"]:(x["isin"],x["mic"],x["figi"]) for x in admitted}
    if any(new.get(i)!=identity for i,identity in old.items()):raise ValueError("reference regression or corporate action; review required")
    oslo=sum(x["mic"]=="XOSL" for x in admitted)
    if not oslo:raise ValueError("no Oslo candidates")
    return {"candidateRows":len(admitted),"osloCandidates":oslo,"priorCandidatesPreserved":len(old),"publicPublication":False}
def promote(client,payload):
    old=read_pointer(client)
    if old and (iso_day(payload["sourceDate"]),datetime.fromisoformat(payload["mappingObservedAt"]))<(iso_day(old["sourceDate"]),datetime.fromisoformat(old["mappingObservedAt"])):raise ValueError("pointer regression")
    raw=json.dumps(payload,sort_keys=True,separators=(",",":")).encode()
    client.put_object(Bucket=BUCKET,Key=POINTER,Body=raw,ContentType="application/json")
    if get(client,POINTER,hashlib.sha256(raw).hexdigest())!=raw:raise ValueError("pointer readback")
def main():
    import boto3
    from botocore.config import Config
    from euronext_daily_receipt import RECEIPT_SHA
    trusted=os.environ.get("GITHUB_REF")=="refs/heads/main" and os.environ.get("GITHUB_EVENT_NAME") in {"push","schedule","workflow_dispatch"}
    account=configuration(os.environ,smoke_only=True)
    client=boto3.client("s3",endpoint_url=f"https://{account}.r2.cloudflarestorage.com",region_name="auto",aws_access_key_id=os.environ["STOCKWATCH_R2_ACCESS_KEY_ID"],aws_secret_access_key=os.environ["STOCKWATCH_R2_SECRET_ACCESS_KEY"],config=Config(signature_version="s3v4",connect_timeout=15,read_timeout=45,retries={"max_attempts":2}))
    now=datetime.now(timezone.utc)
    pointer=read_pointer(client)
    # Read prior evidence even if it is too old for daily quote collection;
    # freshness is checked on the new receipt before promotion.
    prior=read_reference(client,"euronext",KEY.fullmatch(pointer["receiptKey"]).group(1) if pointer else RECEIPT_SHA)
    queue=json.loads((ROOT/"data/price-source-queue-v1.json").read_text())
    summary=run("euronext",retain_private=trusted,inspect_candidates=lambda rows:review(queue,prior,rows,now.date()))
    if trusted:
        key=summary["receiptKey"];match=KEY.fullmatch(key)
        if not match or summary.get("readbackVerified") is not True:raise ValueError("receipt missing")
        meta=json.loads(get(client,key,match.group(1)))
        doc=read_reference(client,"euronext",match.group(1))
        if not 0<=(now.date()-iso_day(doc["sourceDate"])).days<=14 or doc["sourceDate"]!=summary["sourceDate"] or meta["candidateMatches"]!=summary["candidateMatches"]:raise ValueError("reference freshness")
        review(queue,prior,doc["records"],now.date())
        stamp=datetime.fromisoformat(meta["mappingObservedAt"])
        if stamp.tzinfo is None or stamp>datetime.now(timezone.utc):raise ValueError("receipt time")
        promote(client,{"schemaVersion":1,"group":"euronext","receiptKey":key,"sourceDate":doc["sourceDate"],"mappingObservedAt":meta["mappingObservedAt"]})
    print("EURONEXT_REFERENCE_REFRESH "+json.dumps({**summary["downstreamProbe"],"sourceDate":summary["sourceDate"],"pointerUpdated":trusted}),flush=True)
if __name__=="__main__":
    try:main()
    except Exception as exc:
        print("EURONEXT_REFERENCE_REFRESH_FAILED "+type(exc).__name__,flush=True)
        raise SystemExit(1) from None
