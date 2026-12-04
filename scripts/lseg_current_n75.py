"""One overwrite-only LSEG current display snapshot. No archive or raw export."""
import json,re
from datetime import datetime,timezone,timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo
KEY="lseg-current/v1/latest.json"
SOURCE="https://dmd.lseg.com/"
SCOPE="free_informational_current_display"
KIND="observed_xlon_sampled_last_trade"
MAX_AGE=timedelta(days=4)
LONDON=ZoneInfo("Europe/London")
def snapshot(rows,targets,session,now,file_count):
    if now.tzinfo is None or now.utcoffset()!=timedelta(0) or not 1<=file_count<=21 or len(rows)>6:raise ValueError("snapshot scope")
    ids=set()
    for r in rows:
        i=r["listingId"]
        if i in ids or targets.get(r["isin"])!=i or r["date"]!=str(session) or r["mic"]!="XLON" or r["currency"]!="GBP" or r["kind"]!=KIND or r["officialClose"] is not False:raise ValueError("snapshot row")
        ids.add(i)
        if not re.fullmatch(r"\d{1,12}(?:\.\d{1,13})?",r["price"]) or Decimal(r["price"])<=0:raise ValueError("price")
        trade=datetime.fromisoformat(r["tradeTime"]);pub=datetime.fromisoformat(r["publicationTime"])
        if not trade<=pub<=now-timedelta(minutes=15) or now-trade>MAX_AGE or trade.astimezone(LONDON).date()!=session:raise ValueError("timestamp")
    return {"schemaVersion":1,"source":"LSEG","sourceUrl":SOURCE,"scope":SCOPE,"checkedAt":now.isoformat(),"date":str(session),"fileCount":file_count,"rows":sorted(rows,key=lambda x:x["listingId"])}
def storage_client(env):
    from private_r2_archive import storage_configuration
    import boto3
    from botocore.config import Config
    account=storage_configuration(env)
    return boto3.client("s3",endpoint_url=f"https://{account}.r2.cloudflarestorage.com",region_name="auto",aws_access_key_id=env["STOCKWATCH_R2_ACCESS_KEY_ID"],aws_secret_access_key=env["STOCKWATCH_R2_SECRET_ACCESS_KEY"],config=Config(signature_version="s3v4",connect_timeout=15,read_timeout=30,retries={"max_attempts":2}))
def publish(doc,env,*,key=KEY,client=None):
    if key not in {KEY,"lseg-nordic-current/v1/latest.json"}:raise ValueError("snapshot key scope")
    if env.get("GITHUB_REF")!="refs/heads/main" or env.get("GITHUB_EVENT_NAME") not in {"push","schedule","workflow_dispatch"} or env.get("STOCKWATCH_LSEG_DISABLED")=="true":raise ValueError("trusted publication only")
    if not doc["rows"] and key==KEY:raise ValueError("empty eligible snapshot; existing current object unchanged")
    from private_r2_archive import BUCKET
    if client is None:client=storage_client(env)
    raw=json.dumps(doc,separators=(",",":"),sort_keys=True,allow_nan=False).encode()
    if not 0<len(raw)<=16384:raise ValueError("snapshot size")
    # No timestamped keys, raw rows or public file access. Replace only this object.
    client.put_object(Bucket=BUCKET,Key=key,Body=raw,ContentType="application/json")
    body=client.get_object(Bucket=BUCKET,Key=key)["Body"]
    try: check=body.read(len(raw)+1)
    finally:body.close()
    if check!=raw:raise ValueError("readback mismatch")
    return {"rows":len(doc["rows"]),"date":doc["date"],"snapshotReadback":True,"publicWebsiteReadback":False}
