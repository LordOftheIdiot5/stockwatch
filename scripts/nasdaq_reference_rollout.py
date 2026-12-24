"""Read the current private reference (pointer -> receipt -> object) and validate
the runtime projection, exactly as the Workers resolve it.
No raw identities or credentials in logs, artifacts or commits."""
import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from private_r2_archive import configuration, BUCKET

ROOT=Path(__file__).resolve().parents[1]
# The pinned receipt 2084f673... aged past the 14-day reference rule on 12 Dec,
# so this check failed every PR. The weekly listing-identity batch moves this
# pointer; the Workers read it first, and so does this check.
POINTER="listing-identity/v1/current/nordic.json"
# The original pinned receipt stays exported: aquis_daily_recovery (fallback when
# no pointer exists) and esef_bulk_fundamentals import it. This check no longer uses it.
RECEIPT_SHA="2084f673e73013d83072b45b0337afc2f1439524a2b77d4af2f418d6b81b3228"
RECEIPT="listing-identity/v1/receipts/"+RECEIPT_SHA+".json"
RECEIPT_KEY=re.compile(r"listing-identity/v1/receipts/([a-f0-9]{64})\.json")
POINTER_MAX=4096
MAX=1024*1024

def get(client,key,digest):
    obj=client.get_object(Bucket=BUCKET,Key=key)
    body=obj["Body"]
    try:
        if not 0<obj["ContentLength"]<=MAX:
            raise ValueError("reference bound")
        raw=body.read(MAX+1)
    finally:
        body.close()
    if len(raw)!=obj["ContentLength"] or hashlib.sha256(raw).hexdigest()!=digest:
        raise ValueError("reference integrity")
    return raw

def main():
    import boto3
    from botocore.config import Config
    account=configuration(os.environ,smoke_only=True)
    client=boto3.client("s3",endpoint_url=f"https://{account}.r2.cloudflarestorage.com",
        region_name="auto",aws_access_key_id=os.environ["STOCKWATCH_R2_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["STOCKWATCH_R2_SECRET_ACCESS_KEY"],
        config=Config(signature_version="s3v4",connect_timeout=15,read_timeout=30,retries={"max_attempts":2}))
    obj=client.get_object(Bucket=BUCKET,Key=POINTER)
    body=obj["Body"]
    try:
        if not 0<obj["ContentLength"]<=POINTER_MAX:raise ValueError("pointer bound")
        pointer=body.read(POINTER_MAX+1)
    finally:
        body.close()
    if len(pointer)!=obj["ContentLength"]:raise ValueError("pointer size")
    ref=json.loads(pointer)
    match=RECEIPT_KEY.fullmatch(str(ref.get("receiptKey","")))
    if ref.get("schemaVersion")!=1 or ref.get("group")!="nordic" or not match:raise ValueError("pointer scope")
    receipt=get(client,ref["receiptKey"],match[1])
    meta=json.loads(receipt)
    digest=meta["objectSha256"]
    key=meta["objectKey"]
    if len(digest)!=64 or any(c not in "0123456789abcdef" for c in digest) or key!="listing-identity/v1/nordic/"+meta["sourceDate"]+"/"+digest+".json":
        raise ValueError("reference key scope")
    raw=get(client,key,digest)
    with tempfile.TemporaryDirectory() as tmp:
        p,a,b=Path(tmp)/"pointer.json",Path(tmp)/"receipt.json",Path(tmp)/"reference.json"
        p.write_bytes(pointer);a.write_bytes(receipt);b.write_bytes(raw)
        subprocess.run(["node",str(ROOT/"deploy/nasdaq-common/reference-live-check.mjs"),str(p),str(a),str(b)],check=True)

if __name__=="__main__":
    try:main()
    except Exception as exc:
        print("NASDAQ_REFERENCE_ROLLOUT_FAILED "+type(exc).__name__,flush=True)
        raise SystemExit(1) from None
