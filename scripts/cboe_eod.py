"""Validate EOD aggregates in the no-fee/no-agreement EOD scope (Cboe policy pp.5,11).

Review only until a separate live display release passes. Never retain or export tick data.
"""
import re
from datetime import datetime,timezone,timedelta,date
from decimal import Decimal
POLICY="https://cdn.cboe.com/resources/participant_resources/Cboe_Europe_Data_Policy_August_2026.pdf"
SOURCE="https://www.cboe.com/markets/eu/equities/transparency-data/"
def snapshot(rows,now,url):
    m=re.search(r"_CEUX_(\d{8})_daily\.csv$",url)
    if not m or now.tzinfo is None or now.utcoffset()!=timedelta(0) or not 1<=len(rows)<=1000:raise ValueError("EOD source scope")
    session=datetime.strptime(m.group(1),"%Y%m%d").date()
    if not 1<=(now.date()-session).days<=4:raise ValueError("completed day only")
    seen=set()
    for r in rows:
        if r["listingId"] in seen or r["date"]!=str(session) or (r["executionMic"],r["kind"]) not in {("CEUX","observed_ceux_clob_daily_ohlc"),("CHIX","observed_chix_clob_daily_ohlc")} or r["officialClose"] is not False:raise ValueError("EOD row scope")
        seen.add(r["listingId"])
        if type(r["eligibleTradeCount"]) is not int or r["eligibleTradeCount"]<=0:raise ValueError("EOD count")
        for key in ("open","high","low","close"):
            if not re.fullmatch(r"\d{1,12}\.\d{4}",r[key]) or Decimal(r[key])<=0:raise ValueError("EOD price")
        o,h,l,c=[Decimal(r[k]) for k in ("open","high","low","close")]
        if not l<=o<=h or not l<=c<=h:raise ValueError("EOD range")
    return {"schemaVersion":1,"source":"Cboe Europe CEUX public post-trade daily file","sourceUrl":SOURCE,"policy":POLICY,"scope":"prior_session_eod_aggregate_review_only","date":str(session),"checkedAt":now.isoformat(),"rows":sorted(rows,key=lambda r:r["listingId"])}

KEY="cboe-eod/v1/latest.json"
SCOPE="completed_session_eod_aggregate"
def publish(doc,env):
    if env.get("GITHUB_REF")!="refs/heads/main" or env.get("GITHUB_EVENT_NAME") not in {"push","schedule","workflow_dispatch"} or env.get("STOCKWATCH_CBOE_EOD_DISABLED")=="true":
        raise ValueError("trusted EOD publication only")
    import json,boto3
    from botocore.config import Config
    from private_r2_archive import BUCKET,configuration
    account=configuration(env,smoke_only=True)
    client=boto3.client("s3",endpoint_url=f"https://{account}.r2.cloudflarestorage.com",region_name="auto",aws_access_key_id=env["STOCKWATCH_R2_ACCESS_KEY_ID"],aws_secret_access_key=env["STOCKWATCH_R2_SECRET_ACCESS_KEY"],config=Config(signature_version="s3v4",connect_timeout=15,read_timeout=30,retries={"max_attempts":2}))
    # Only the compact daily aggregates, not tick times, trade IDs or raw rows.
    value=dict(doc,scope=SCOPE)
    raw=json.dumps(value,separators=(",",":"),sort_keys=True,allow_nan=False).encode()
    if not 0<len(raw)<=512*1024:raise ValueError("snapshot size")
    client.put_object(Bucket=BUCKET,Key=KEY,Body=raw,ContentType="application/json")
    body=client.get_object(Bucket=BUCKET,Key=KEY)["Body"]
    try: result=body.read(len(raw)+1)
    finally:body.close()
    if result!=raw:raise ValueError("readback mismatch")
    return {"rows":len(value["rows"]),"date":value["date"],"snapshotReadback":True,"publicWebsiteReadback":False}
