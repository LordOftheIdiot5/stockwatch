"""Persist compact, private, immutable archive verification receipts, not source data."""
import argparse,hashlib,json,os,re
from datetime import datetime,timezone
from pathlib import Path
from private_observation_archive import verified_put,payload
from lseg_current_n75 import storage_client

OBSERVATIONS={"eurostat-roro","usda-grain-indices","worldbank-port-traffic","unctad-connectivity","official-energy-macro","official-fx-macro","entsoe-open","twse-taiex","tpex-tpex","twse-formosa","esma-identity"}
STATISTICS={"housing-n77","housing-norway-n77","housing-uk-h93-compact","housing-sweden-n79","housing-denmark-n80","housing-netherlands-n85","housing-history-h109","housing-finland-h110","housing-mortgage-h113","housing-mortgage-h114","housing-geography-n77","materials-n77","mineral-facility-summary-n78","mineral-geography-n82"}
STORED={"created","already_present"}
def parse_lines(raw,statistics=False):
    if not isinstance(raw,str) or len(raw)>128*1024:raise ValueError("receipt input bound")
    out=[]
    for line in raw.splitlines():
        if statistics:
            if not line.startswith("N85_STAT_ARCHIVE "):continue
            line=line.removeprefix("N85_STAT_ARCHIVE ")
        elif not line.startswith("{"):continue
        row=json.loads(line)
        if not isinstance(row,dict):raise ValueError("receipt row")
        out.append(row)
    return out

def build(observation_rows,statistic_rows,run_id,attempt,revision,now):
    if not re.fullmatch(r"[1-9][0-9]{0,20}",run_id) or not re.fullmatch(r"[1-9][0-9]{0,5}",attempt) or not re.fullmatch(r"[a-f0-9]{40}",revision) or now.utcoffset()!=timezone.utc.utcoffset(now):
        raise ValueError("run identity")
    rows=[];seen=set()
    for raw,allowed in ((observation_rows,OBSERVATIONS|{"scanner-observations"}),(statistic_rows,STATISTICS)):
        for row in raw:
            ident=row.get("dataset");status=row.get("storageStatus")
            if ident not in allowed or row.get("publicPublication") is not False:raise ValueError("dataset scope")
            # Scanner may have multiple distinct market-date partitions. Never
            # copy prices, keys, private identities or unreviewed fields.
            day=row.get("day")
            if ident=="scanner-observations":
                if any(k in row for k in ("series","observations","sourceDate","throughDate")):
                    raise ValueError("unexpected scanner fields")
                if status in STORED:
                    if (not isinstance(day,str) or type(row.get("records")) is not int
                            or not 0 < row["records"] <= 1_000_000):
                        raise ValueError("invalid scanner count or partition")
                elif (any(k in row for k in ("day","bytes","records"))
                      or row.get("readbackVerified",False) is not False):
                    raise ValueError("unstored scanner evidence")
            key=(ident,day if ident=="scanner-observations" else None)
            if key in seen:raise ValueError("duplicate receipt")
            seen.add(key)
            item={"dataset":ident,"status":status}
            if status in STORED:
                if row.get("readbackVerified") is not True or type(row.get("bytes")) is not int or not 0<row["bytes"]<=64*1024*1024:raise ValueError("unverified object")
                item.update(readbackVerified=True,bytes=row["bytes"])
                for field in ("records","series","observations"):
                    if field in row:
                        n=row[field]
                        if type(n) is not int or not 0<=n<=1000000:raise ValueError("count bound")
                        item[field]=n
                for field in ("day","throughDate","sourceDate"):
                    if field in row:
                        value=row[field]
                        if not isinstance(value,str) or datetime.strptime(value,"%Y-%m-%d").date().isoformat()!=value or value>now.date().isoformat():raise ValueError("source date")
                        item[field]=value
                if ident in STATISTICS:
                    digest=row.get("sha256")
                    if not isinstance(digest,str) or not re.fullmatch(r"[a-f0-9]{64}",digest):raise ValueError("statistical digest")
                    item["sha256"]=digest
            elif ident=="scanner-observations" and status in {"permission_pending","no_valid_observations"}:
                item["readbackVerified"]=False
            else:raise ValueError("failed or unknown archive status")
            rows.append(item)
    scanner = [r for r in rows if r["dataset"]=="scanner-observations"]
    if len(scanner)>1 and any(r["status"] not in STORED for r in scanner):
        raise ValueError("inconsistent scanner retention")
    if len(rows)>64:
        raise ValueError("archive index row bound")
    if {r["dataset"] for r in rows}!=OBSERVATIONS|STATISTICS|{"scanner-observations"}:raise ValueError("incomplete archive receipt")
    stored=[r for r in rows if r["status"] in STORED]
    return {"schemaVersion":1,"scope":"private_archive_verification_metadata","runId":run_id,"attempt":attempt,"revision":revision,"checkedAt":now.isoformat(),
        "verifiedObjects":len(stored),"verifiedBytes":sum(r["bytes"] for r in stored),"createdObjects":sum(r["status"]=="created" for r in stored),
        "reusedObjects":sum(r["status"]=="already_present" for r in stored),"scannerRetentionStatuses":sorted({r["status"] for r in rows if r["dataset"]=="scanner-observations"}),"datasets":sorted(rows,key=lambda r:(r["dataset"],r.get("day",""))),"publicPublication":False}

def store(client,doc):
    raw=payload(doc)
    if not 0<len(raw)<=65536:raise ValueError("manifest bound")
    digest=hashlib.sha256(raw).hexdigest()
    key="archive-verification/v1/"+doc["checkedAt"][:10]+"/"+digest+".json"
    status=verified_put(client,raw,key,{"type":"archive-verification","publicpublication":"false"},"application/json")
    return {"status":status,"readbackVerified":True,"verifiedObjects":doc["verifiedObjects"],"verifiedBytes":doc["verifiedBytes"],"createdObjects":doc["createdObjects"],"reusedObjects":doc["reusedObjects"],"scannerRetentionStatuses":doc["scannerRetentionStatuses"],"publicPublication":False}

POINTER="archive-verification/v1/current.json"
def pointer_for(doc):
    stamp=doc["checkedAt"]
    return {"schemaVersion":1,"scope":"private_archive_verification_pointer","checkedAt":stamp,
        "receiptKey":"archive-verification/v1/"+stamp[:10]+"/"+hashlib.sha256(payload(doc)).hexdigest()+".json",
        "publicPublication":False}

def checked_pointer(doc):
    if not isinstance(doc,dict) or set(doc)!={"schemaVersion","scope","checkedAt","receiptKey","publicPublication"} or type(doc["schemaVersion"]) is not int or doc["schemaVersion"]!=1 or doc["scope"]!="private_archive_verification_pointer" or doc["publicPublication"] is not False:
        raise ValueError("pointer schema")
    stamp=doc["checkedAt"]
    if not isinstance(stamp,str) or not isinstance(doc["receiptKey"],str):raise ValueError("pointer type")
    ts=datetime.fromisoformat(stamp)
    if ts.utcoffset()!=timezone.utc.utcoffset(ts) or ts.date().isoformat()!=stamp[:10] or not re.fullmatch(r"archive-verification/v1/"+re.escape(stamp[:10])+r"/[a-f0-9]{64}\.json",doc["receiptKey"]):
        raise ValueError("pointer scope")
    return ts

def read_pointer(client):
    from private_r2_archive import BUCKET
    try:obj=client.get_object(Bucket=BUCKET,Key=POINTER)
    except Exception as exc:
        if getattr(exc,"response",{}).get("ResponseMetadata",{}).get("HTTPStatusCode")==404:return None
        raise
    body=obj["Body"]
    try:raw=body.read(4097)
    finally:body.close()
    if not 0<len(raw)<=4096:raise ValueError("pointer bound")
    doc=json.loads(raw)
    checked_pointer(doc)
    return doc

def promote_pointer(client,doc):
    """Call only after verified immutable receipt storage.
    The existing archive workflow serializes this sole producer; no cross-client lock.
    """
    from private_r2_archive import BUCKET
    proposed=pointer_for(doc)
    stamp=checked_pointer(proposed)
    prior=read_pointer(client)
    if prior is not None:
        previous=checked_pointer(prior)
        if previous>stamp:raise ValueError("pointer regression")
        if previous==stamp:
            if prior!=proposed:raise ValueError("pointer timestamp conflict")
            return "already_current"
    raw=payload(proposed)
    client.put_object(Bucket=BUCKET,Key=POINTER,Body=raw,ContentType="application/json")
    if read_pointer(client)!=proposed:raise ValueError("pointer readback mismatch")
    return "updated"

def verify_scanner_counts(doc, root):
    """Reconcile this checkout before writing a new receipt. Legacy receipts stay immutable."""
    from collections import Counter
    from private_observation_archive import scanner_observations
    scanner = [r for r in doc["datasets"] if r["dataset"]=="scanner-observations"]
    if len(scanner)==1 and scanner[0]["status"]=="permission_pending":
        return
    snapshot = json.loads((root/"data/signals.json").read_bytes())
    expected = Counter(r["date"] for r in scanner_observations(snapshot))
    if not expected and len(scanner)==1 and scanner[0]["status"]=="no_valid_observations":
        return
    actual = {r["day"]:r["records"] for r in scanner if r["status"] in STORED}
    if not expected or len(actual)!=len(scanner) or actual!=dict(expected):
        raise ValueError("scanner partition mismatch")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--observations",required=True,type=Path)
    parser.add_argument("--statistics",required=True,type=Path)
    args=parser.parse_args()
    env=dict(os.environ)
    if env.get("GITHUB_REF")!="refs/heads/main" or env.get("GITHUB_EVENT_NAME") not in {"push","schedule","workflow_dispatch"}:raise ValueError("trusted main required")
    for path in (args.observations,args.statistics):
        if path.stat().st_size>128*1024:raise ValueError("receipt input bound")
    doc=build(parse_lines(args.observations.read_text()),parse_lines(args.statistics.read_text(),True),env["GITHUB_RUN_ID"],env["GITHUB_RUN_ATTEMPT"],env["ARCHIVE_REVISION"],datetime.now(timezone.utc))
    verify_scanner_counts(doc,Path(__file__).resolve().parents[1])
    client=storage_client(env)
    receipt=store(client,doc)
    print("CF01_ARCHIVE_VERIFICATION "+json.dumps(receipt,sort_keys=True),flush=True)
    pointer_status=promote_pointer(client,doc)
    print("CF01_ARCHIVE_POINTER "+json.dumps({"status":pointer_status,"readbackVerified":True,"publicPublication":False},sort_keys=True),flush=True)

if __name__=="__main__":
    try:main()
    except Exception as exc:
        print("CF01_ARCHIVE_VERIFICATION_FAILED "+type(exc).__name__,flush=True)
        raise SystemExit(1) from None
