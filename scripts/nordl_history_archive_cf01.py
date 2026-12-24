"""Reconcile local historical coverage with the current verified private archive receipt.
Read only; no source values, vendor queries, storage writes or publication.
"""
import json,os,re,sys
from datetime import datetime,timezone
from nordl_history_coverage_cf01 import FILES,discover
from archive_index_rehearsal_cf01 import read_current
from d1_archive_canary_cf01 import plan_from_receipt
from lseg_current_n75 import storage_client

EXPECTED={f.removesuffix(".json") for f in FILES}

def reconcile(coverage,plan):
    # plan must originate from the existing validated receipt adapter in production.
    local={}
    for row in coverage:
        ident=row["dataset"]
        digest=row["snapshotSha256"]
        count=row["snapshotVerifiedRecords"]
        if ident not in EXPECTED or not re.fullmatch(r"[a-f0-9]{64}",digest) or type(count) is not int or count<=0:
            raise ValueError("coverage scope")
        if row.get("publicPublication") is not False:
            raise ValueError("coverage publication")
        if ident in local and local[ident]!=(digest,count):
            raise ValueError("conflicting snapshot metadata")
        local[ident]=(digest,count)
    if set(local)!=EXPECTED:raise ValueError("incomplete coverage")
    archived={}
    for row in plan["rows"]:
        ident=row[1]
        if ident not in EXPECTED:continue
        if ident in archived:raise ValueError("duplicate statistical receipt")
        archived[ident]=row
    outcomes={}
    for ident,(digest,count) in sorted(local.items()):
        row=archived.get(ident)
        if row is None:
            status="not_in_current_receipt"
        elif row[3] not in {"created","already_present"} or type(row[4]) is not int or row[4]<=0:
            status="not_verified_in_current_receipt"
        elif row[9]!=digest:
            status="snapshot_hash_mismatch"
        elif type(row[5]) is not int or row[5]!=count:
            status="record_count_mismatch"
        else:
            status="receipt_match"
        outcomes[ident]=status
    matched=sum(v=="receipt_match" for v in outcomes.values())
    return {"status":"reconciled" if matched==len(EXPECTED) else "incomplete",
            "expectedSnapshots":len(EXPECTED),"matchedSnapshots":matched,
            "receiptCheckedAt":plan["run"][4],
            "datasets":[{"dataset":ident,"status":status} for ident,status in outcomes.items()],
            "currentReceiptIntegrityVerified":True,
            "freshIndividualObjectReadback":False,
            "productionD1Written":False,"publicPublication":False}

def main():
    env=dict(os.environ)
    if env.get("GITHUB_REF")!="refs/heads/main" or env.get("GITHUB_EVENT_NAME") not in {"push","workflow_dispatch"}:
        raise ValueError("trusted main required")
    coverage=discover()
    key,raw=read_current(storage_client(env),datetime.now(timezone.utc))
    result=reconcile(coverage,plan_from_receipt(key,raw))
    print("CF01_HISTORY_ARCHIVE_RECONCILIATION "+json.dumps(result,sort_keys=True),flush=True)
    return 0 if result["status"]=="reconciled" else 1

if __name__=="__main__":
    try:sys.exit(main())
    except Exception as exc:
        print("CF01_HISTORY_ARCHIVE_RECONCILIATION_FAILED "+type(exc).__name__,flush=True)
        sys.exit(1)
