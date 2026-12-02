"""One ordinary hosted-browser trial of advertised Nordic CSV downloads.
No Cloudflare collector reset, price upload, raw retention or alternative endpoints.
"""
import json,os,subprocess,tempfile
from pathlib import Path
from datetime import datetime,timezone
from nasdaq_csv_connect import download,check_batch
from nasdaq_reference_rollout import RECEIPT,RECEIPT_SHA,get
from private_r2_archive import configuration
def main():
    import boto3
    from botocore.config import Config
    account=configuration(os.environ,smoke_only=True)
    client=boto3.client("s3",endpoint_url=f"https://{account}.r2.cloudflarestorage.com",region_name="auto",
        aws_access_key_id=os.environ["STOCKWATCH_R2_ACCESS_KEY_ID"],aws_secret_access_key=os.environ["STOCKWATCH_R2_SECRET_ACCESS_KEY"],
        config=Config(signature_version="s3v4",connect_timeout=15,read_timeout=45,retries={"max_attempts":2}))
    receipt=get(client,RECEIPT,RECEIPT_SHA);meta=json.loads(receipt)
    raw=get(client,meta["objectKey"],meta["objectSha256"])
    print("HOSTED_NASDAQ reference_readback_ok",flush=True)
    items=download(6,"chrome",False)[:-1]
    check_batch(items,datetime.now(timezone.utc))
    print("HOSTED_NASDAQ five_advertised_downloads_ok",flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        a,b,c=[Path(tmp)/n for n in ("receipt.json","reference.json","files.json")]
        a.write_bytes(receipt);b.write_bytes(raw)
        c.write_text(json.dumps([{"name":n,"text":v.decode("utf-8-sig")} for n,v in items]),encoding="utf-8")
        subprocess.run(["node","deploy/nasdaq-common/hosted-check.mjs",str(a),str(b),str(c)],check=True)
if __name__=="__main__":
    try:main()
    except Exception as e:
        print("HOSTED_NASDAQ_FAILED "+type(e).__name__,flush=True)
        raise SystemExit(1) from None
