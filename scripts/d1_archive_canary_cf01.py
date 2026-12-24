"""CF01p: bounded initial D1 metadata migration and actual receipt canary.
No resource creation, arbitrary SQL, provider fetch, or changes to other databases.
"""
import base64,json,os,re,sqlite3,subprocess,sys
from datetime import datetime,timezone
from urllib.request import Request,build_opener
from urllib.error import HTTPError
from pathlib import Path
from archive_index_rehearsal_cf01 import read_current,ROOT
from d1_placement_preflight_cf01 import PROPOSED,NoRedirect,fetch,classify
from lseg_current_n75 import storage_client
sys.path.insert(0,str(ROOT/"deploy/cloudflare-migration"))
from schema_guard import classify as classify_schema, require_stable

SCHEMA=ROOT/"docs/nordl-schema/0004_archive_verification.sql"
RUN="nordl_archive_verification_runs"
DATA="nordl_archive_verification_datasets"
SCHEMA_QUERY="SELECT type,name,tbl_name,sql FROM sqlite_master WHERE substr(name,1,7)!='sqlite_' AND substr(name,1,4)!='_cf_' ORDER BY name"
RUN_COLS="receipt_sha,run_id,attempt,revision,checked_at,object_key,verified_objects,verified_bytes,created_objects,reused_objects"
DATA_COLS="receipt_sha,dataset,partition_day,status,verified_bytes,records,observations,series,source_date,object_sha"
UUID=r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}"
def compact(obj):return json.dumps(obj,separators=(",",":"),allow_nan=False)
def sql_statements():
    sql=re.sub(r"^--[^\n]*","",SCHEMA.read_text(),flags=re.M)
    return [s.strip() for s in sql.split(";") if s.strip()]
def normal_schema(rows):
    return sorted((r["type"],r["name"],r["tbl_name"],re.sub(r"\s+","",re.sub(r"\bIF NOT EXISTS\b","",r["sql"],flags=re.I)).lower()) for r in rows)
def expected_schema():
    with sqlite3.connect(":memory:") as db:
        db.row_factory=sqlite3.Row
        db.executescript(SCHEMA.read_text())
        return normal_schema([dict(r) for r in db.execute(SCHEMA_QUERY)])
def api(account,ident,token,body=None):
    if not re.fullmatch(r"[a-fA-F0-9]{32}",account) or not re.fullmatch(UUID,ident) or not token:raise ValueError("credentials or target scope")
    url=f"https://api.cloudflare.com/client/v4/accounts/{account}/d1/database/{ident}"+("/query" if body is not None else "")
    raw=None if body is None else compact(body).encode()
    if raw is not None and len(raw)>131072:raise ValueError("request bound")
    req=Request(url,data=raw,headers={"Authorization":"Bearer "+token,"Content-Type":"application/json","Accept":"application/json","User-Agent":"Nordl D1 archive canary"},method="POST" if body is not None else "GET")
    with build_opener(NoRedirect()).open(req,timeout=30) as resp:
        if resp.status!=200 or resp.geturl()!=url:raise ValueError("response scope")
        data=resp.read(262145)
    if not 0<len(data)<=262144:raise ValueError("response bound")
    doc=json.loads(data)
    if not isinstance(doc,dict) or doc.get("success") is not True:raise ValueError("api result")
    return doc["result"]

def resolve(env,inventory=fetch,call=api,incremental=False):
    allowed={"push","workflow_dispatch","schedule"} if incremental else {"push","workflow_dispatch"}
    if env.get("GITHUB_REF")!="refs/heads/main" or env.get("GITHUB_EVENT_NAME") not in allowed:raise ValueError("trusted main required")
    account=env.get("CLOUDFLARE_ACCOUNT_ID","").strip()
    read=env.get("CLOUDFLARE_D1_READ_TOKEN","").strip()
    write=env.get("CLOUDFLARE_D1_WRITE_TOKEN","").strip()
    if not re.fullmatch(r"[a-fA-F0-9]{32}",account) or not read or not write or read==write:raise ValueError("distinct credentials required")
    doc=inventory(account,read)
    check=classify(doc)
    if check["status"]!="inventory_verified" or check["proposedTarget"]!="present":raise ValueError("target not verified")
    target=next(x for x in doc["result"] if x["name"]==PROPOSED)
    ident=target["uuid"]
    detail=call(account,ident,write)
    if not isinstance(detail,dict) or detail.get("name")!=PROPOSED or detail.get("uuid")!=ident:raise ValueError("write token target mismatch")
    return account,ident,read,write

def q(sql,params=None):
    return {"sql":sql,**({"params":params} if params is not None else {})}
def execute(call,account,ident,token,queries):
    if not 0<len(queries)<=8:raise ValueError("query batch bound")
    result=call(account,ident,token,{"batch":queries})
    if not isinstance(result,list) or len(result)!=len(queries) or any(not isinstance(x,dict) or x.get("success") is not True or not isinstance(x.get("results"),list) for x in result):raise ValueError("query result")
    return result

def plan_from_receipt(key,raw):
    input_doc=compact({"key":key,"receipt":base64.b64encode(raw).decode("ascii")})
    proc=subprocess.run(["node",str(ROOT/"scripts/nordl-archive-index-rehearsal-cf01.mjs"),"--plan"],input=input_doc,text=True,capture_output=True,timeout=30)
    if proc.returncode or not 0<len(proc.stdout)<=65536:raise ValueError("validated plan unavailable")
    plan=json.loads(proc.stdout)
    if not isinstance(plan,dict) or not isinstance(plan.get("run"),list) or len(plan["run"])!=10 or not isinstance(plan.get("rows"),list) or not 1<=len(plan["rows"])<=64 or any(not isinstance(row,list) or len(row)!=10 for row in plan["rows"]):raise ValueError("plan bound")
    if plan["run"][0]!=plan["sha"] or not re.fullmatch(r"[a-f0-9]{64}",plan["sha"]) or plan["run"][5]!=key or any(row[0]!=plan["sha"] for row in plan["rows"]):raise ValueError("plan lineage")
    return plan

def rows_of(result,cols):
    names=cols.split(",")
    return [tuple(x[n] for n in names) for x in result["results"]]
def readback(query,plan):
    run=plan["run"]
    result=query([
        q(f"SELECT {RUN_COLS} FROM {RUN} WHERE receipt_sha=? OR (run_id=? AND attempt=?) LIMIT 2",[run[0],run[1],run[2]]),
        q(f"SELECT {DATA_COLS} FROM {DATA} WHERE receipt_sha=? ORDER BY dataset,partition_day LIMIT 65",[run[0]])])
    actual_run=rows_of(result[0],RUN_COLS);actual_rows=rows_of(result[1],DATA_COLS)
    if not actual_run and not actual_rows:return False
    if actual_run!=[tuple(run)] or actual_rows!=sorted(map(tuple,plan["rows"]),key=lambda x:(x[1],x[2])):raise ValueError("existing or readback mismatch")
    return True

def insert_query(table,cols,rows,conflict):
    # JSON string parameter keeps all actual values out of the SQL text,
    # including nullable fields and numeric metadata.
    expr=",".join(f"json_extract(value,'$[{i}]')" for i in range(10))
    return q(f"INSERT INTO {table} ({cols}) SELECT {expr} FROM json_each(?) WHERE true ON CONFLICT({conflict}) DO NOTHING",[compact(rows)])

def check_archive_run(env,plan):
    run=plan["run"]
    if (run[1],run[2],run[3])!=(env.get("GITHUB_RUN_ID"),env.get("GITHUB_RUN_ATTEMPT"),env.get("ARCHIVE_REVISION")):
        raise ValueError("receipt does not belong to this completed archive run")

def migrate_and_index(env,plan,inventory=fetch,call=api,incremental=False):
    if incremental:check_archive_run(env,plan)
    account,ident,read,write=resolve(env,inventory,call,incremental)
    def query(queries):return execute(call,account,ident,read,queries)
    def mutate(queries):return execute(call,account,ident,write,queries)
    before=classify_schema(query([q(SCHEMA_QUERY)])[0]["results"],ROOT)
    migrated=False
    if before=="empty":
        if incremental:raise ValueError("incremental indexing requires existing accepted schema")
        statements=sql_statements()
        if len(statements)!=4:raise ValueError("migration scope")
        mutate([q(x) for x in statements]);migrated=True
    after=classify_schema(query([q(SCHEMA_QUERY)])[0]["results"],ROOT)
    require_stable(before,after,initial_creation=migrated)
    prior=readback(query,plan)
    if not prior:
        mutate([insert_query(RUN,RUN_COLS,[plan["run"]],"receipt_sha"),insert_query(DATA,DATA_COLS,plan["rows"],"receipt_sha,dataset,partition_day")])
    if not readback(query,plan):raise ValueError("receipt missing after write")
    # Repeat read-only exact reconciliation; an already-indexed rerun does not write.
    return {"status":"indexed_verified","targetNameVerified":True,"schemaReadbackVerified":True,"schemaCreated":migrated,
        "receiptPreviouslyIndexed":prior,"receiptReadbackVerified":True,"indexedRuns":1,"indexedDatasetRows":len(plan["rows"]),
        "verifiedObjects":plan["run"][6],"verifiedBytes":plan["run"][7],"productionD1Written":migrated or not prior,"publicPublication":False}

def main():
    env=dict(os.environ)
    args=sys.argv[1:]
    if args not in ([],["--incremental"]):raise ValueError("unsupported invocation")
    incremental=bool(args)
    allowed={"push","workflow_dispatch","schedule"} if incremental else {"push","workflow_dispatch"}
    if env.get("GITHUB_REF")!="refs/heads/main" or env.get("GITHUB_EVENT_NAME") not in allowed:raise ValueError("trusted main required")
    key,raw=read_current(storage_client(env),datetime.now(timezone.utc))
    plan=plan_from_receipt(key,raw)
    result=migrate_and_index(env,plan,incremental=incremental)
    result["mode"]="incremental" if incremental else "canary"
    print("CF01_D1_CANARY "+json.dumps(result,sort_keys=True),flush=True)

if __name__=="__main__":
    try:main()
    except Exception as exc:
        # Never log SQL, receipt content, credentials, URL or account identifiers.
        print("CF01_D1_CANARY_FAILED "+json.dumps({"type":type(exc).__name__,"httpStatus":exc.code if isinstance(exc,HTTPError) else None}),flush=True)
        sys.exit(1)
