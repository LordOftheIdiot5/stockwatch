"""CF01r: read-only independent verification of the private archive index."""
import json,os,re,sys
from datetime import datetime,timezone
from urllib.error import HTTPError
from archive_index_rehearsal_cf01 import read_current
from d1_archive_canary_cf01 import api,execute,q,plan_from_receipt,readback,classify_schema,ROOT,SCHEMA_QUERY,RUN,DATA
from d1_placement_preflight_cf01 import PROPOSED,fetch,classify
from lseg_current_n75 import storage_client

def resolve_read(env,inventory=fetch,call=api):
    if env.get("GITHUB_REF")!="refs/heads/main" or env.get("GITHUB_EVENT_NAME") not in {"push","workflow_dispatch","workflow_run"}:raise ValueError("trusted main required")
    account=env.get("CLOUDFLARE_ACCOUNT_ID","").strip()
    token=env.get("CLOUDFLARE_D1_READ_TOKEN","").strip()
    if not re.fullmatch(r"[a-fA-F0-9]{32}",account) or not token:raise ValueError("read credentials required")
    doc=inventory(account,token)
    check=classify(doc)
    if check["status"]!="inventory_verified" or check["proposedTarget"]!="present":raise ValueError("target not verified")
    ident=next(x["uuid"] for x in doc["result"] if x["name"]==PROPOSED)
    detail=call(account,ident,token)
    if not isinstance(detail,dict) or detail.get("name")!=PROPOSED or detail.get("uuid")!=ident:raise ValueError("target mismatch")
    return account,ident,token,detail

def health(env,plan,inventory=fetch,call=api):
    account,ident,token,detail=resolve_read(env,inventory,call)
    def query(queries):
        if any(not x["sql"].startswith("SELECT ") for x in queries):raise ValueError("read only")
        return execute(call,account,ident,token,queries)
    schema_state=classify_schema(query([q(SCHEMA_QUERY)])[0]["results"],ROOT)
    if schema_state not in {"legacy","expanded","source-checked","fingrid-indexed","archive-indexed"}:raise ValueError("schema mismatch")
    current=readback(query,plan)
    # Count only a bounded recent sample (max 31 runs, max 65 rows per selected receipt).
    # Never call COUNT(*) over the growing archive history on routine monitoring.
    recent=query([q(f"SELECT receipt_sha,checked_at,verified_objects FROM {RUN} ORDER BY checked_at DESC,receipt_sha LIMIT 31")])[0]["results"]
    if len(recent)>31:raise ValueError("history bound")
    if any(not isinstance(x.get("receipt_sha"),str) or not re.fullmatch(r"[a-f0-9]{64}",x["receipt_sha"]) or type(x.get("verified_objects")) is not int or not 0<=x["verified_objects"]<=64 for x in recent):raise ValueError("history schema")
    latest=recent[0]["checked_at"] if recent else None
    if latest is not None and (not isinstance(latest,str) or datetime.fromisoformat(latest).tzinfo is None):raise ValueError("history timestamp")
    if current and not recent:raise ValueError("history mismatch")
    # Cloudflare's file_size is database metadata, not billed bytes or R2 volume.
    size=detail.get("file_size")
    if type(size) is not int or size<0:size=None
    return {"status":"healthy" if current else "index_lag","targetVerified":True,"schemaVerified":True,
        "currentReceiptIndexed":current,"currentReceiptCheckedAt":plan["run"][4],
        "currentReceiptDatasetRows":len(plan["rows"]) if current else 0,
        "currentReceiptVerifiedObjects":plan["run"][6],"recentIndexedRuns":len(recent),"recentHistoryLimit":31,
        "recentHistoryTruncatedOrAtLimit":len(recent)==31,"latestIndexedAt":latest,"databaseFileBytes":size,
        "accountUsageVerified":False,"productionD1Written":False,"publicPublication":False}

def main():
    env=dict(os.environ)
    if env.get("GITHUB_REF")!="refs/heads/main" or env.get("GITHUB_EVENT_NAME") not in {"push","workflow_dispatch","workflow_run"}:raise ValueError("trusted main required")
    key,raw=read_current(storage_client(env),datetime.now(timezone.utc))
    result=health(env,plan_from_receipt(key,raw))
    print("CF01_D1_HEALTH "+json.dumps(result,sort_keys=True),flush=True)
    return 0 if result["status"]=="healthy" else 1

if __name__=="__main__":
    try:sys.exit(main())
    except Exception as exc:
        print("CF01_D1_HEALTH_FAILED "+json.dumps({"type":type(exc).__name__,"httpStatus":exc.code if isinstance(exc,HTTPError) else None}),flush=True)
        sys.exit(1)
