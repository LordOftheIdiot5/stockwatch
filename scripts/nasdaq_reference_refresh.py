"""Weekly Nordic identity refresh in the existing private reference workflow.
Only a pointer to a verified content-addressed receipt is mutable. No prices."""
import hashlib
import json
import os
import re
from datetime import datetime
from listing_identity_batch import run,ROOT
from nasdaq_reference_review import inventory,review,read,CCY
from research_coverage import valid_figi
from private_r2_archive import configuration,BUCKET
from nasdaq_reference_rollout import get

POINTER="listing-identity/v1/current/nordic.json"
KEY=re.compile(r"listing-identity/v1/receipts/([a-f0-9]{64})\.json")
MIN_CANDIDATES=225

def target_inventory(rows,symbols):
    return {r["id"]:(r["figi"],r["mic"]) for r in rows
            if r.get("mic") in CCY and valid_figi(r.get("figi")) and r["id"] in symbols}

def pointer_payload(receipt_key,receipt,summary):
    if (not KEY.fullmatch(receipt_key) or receipt.get("schemaVersion")!=1 or
        receipt.get("readbackVerified") is not True or receipt.get("publicPublication") is not False or
        receipt.get("currentStateEstablished") is not False or receipt.get("sourceDate")!=summary["sourceDate"] or
        receipt.get("candidateMatches")!=summary["candidateMatches"] or
        summary["downstreamProbe"]["candidateRows"]<MIN_CANDIDATES):
        raise ValueError("unverified or materially incomplete reference")
    stamp=datetime.fromisoformat(receipt["mappingObservedAt"])
    if stamp.tzinfo is None:
        raise ValueError("reference time must include timezone")
    return {"schemaVersion":1,"group":"nordic","receiptKey":receipt_key,
            "sourceDate":receipt["sourceDate"],"mappingObservedAt":receipt["mappingObservedAt"]}

def write_pointer(client,payload):
    # This workflow shares the existing identity workflow concurrency group.
    try:
        prior=client.get_object(Bucket=BUCKET,Key=POINTER)
    except Exception as exc:
        response=getattr(exc,"response",{})
        if response.get("ResponseMetadata",{}).get("HTTPStatusCode")!=404:
            raise
        prior=None
    if prior:
        body=prior["Body"]
        try:
            if not 0<prior["ContentLength"]<=4096:raise ValueError("pointer bound")
            previous=json.loads(body.read(4097))
        finally:body.close()
        if previous.get("schemaVersion")!=1 or previous.get("group")!="nordic" or not KEY.fullmatch(previous.get("receiptKey","")):
            raise ValueError("invalid existing pointer")
        before=(previous["sourceDate"],datetime.fromisoformat(previous["mappingObservedAt"]))
        after=(payload["sourceDate"],datetime.fromisoformat(payload["mappingObservedAt"]))
        if before>after:return "newer_pointer_preserved"
        if previous==payload:return "unchanged"
    raw=json.dumps(payload,sort_keys=True,separators=(",",":")).encode()
    client.put_object(Bucket=BUCKET,Key=POINTER,Body=raw,ContentType="application/json")
    if get(client,POINTER,hashlib.sha256(raw).hexdigest())!=raw:raise ValueError("pointer readback")
    return "updated"

def main():
    if os.environ.get("STOCKWATCH_IDENTITY_PRIVATE_RETENTION")!="true":
        raise ValueError("private retention scope required")
    rows,symbols=inventory(ROOT)
    fixed=read(ROOT,"scripts/nasdaq_official_csv_targets.json")["records"]
    targets=target_inventory(rows,symbols)
    def inspect(candidates):
        result=review(candidates,rows,symbols,fixed,require_missing=False)
        if result["candidateRows"]<MIN_CANDIDATES:raise ValueError("material reference coverage loss")
        return result
    summary=run("nordic",retain_private=True,inspect_candidates=inspect,targets_override=targets)
    if not summary.get("readbackVerified"):raise ValueError("receipt missing")
    key=summary["receiptKey"]
    match=KEY.fullmatch(key)
    if not match:raise ValueError("receipt key scope")
    import boto3
    from botocore.config import Config
    account=configuration(os.environ,smoke_only=True)
    client=boto3.client("s3",endpoint_url=f"https://{account}.r2.cloudflarestorage.com",
        region_name="auto",aws_access_key_id=os.environ["STOCKWATCH_R2_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["STOCKWATCH_R2_SECRET_ACCESS_KEY"],
        config=Config(signature_version="s3v4",connect_timeout=15,read_timeout=30,retries={"max_attempts":2}))
    receipt=json.loads(get(client,key,match.group(1)))
    payload=pointer_payload(key,receipt,summary)
    state=write_pointer(client,payload)
    print("NASDAQ_REFERENCE_REFRESH "+json.dumps({"status":state,"sourceDate":payload["sourceDate"],
         "candidateRows":summary["downstreamProbe"]["candidateRows"],"publicPrices":0}),flush=True)

if __name__=="__main__":
    try:main()
    except Exception as exc:
        print("NASDAQ_REFERENCE_REFRESH_FAILED "+type(exc).__name__,flush=True)
        raise SystemExit(1) from None
