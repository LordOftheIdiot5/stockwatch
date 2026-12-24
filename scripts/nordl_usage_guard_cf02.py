"""Account-wide included-usage preflight; no API calls or resource mutations."""
import argparse,json,math,sys
from datetime import datetime,timezone
from pathlib import Path
LIMITS={
 "worker_requests":10000000,"worker_cpu_ms":30000000,
 "d1_rows_read":25000000000,"d1_rows_written":50000000,"d1_storage_gb":5,
 "r2_standard_gb_month":10,"r2_class_a":1000000,"r2_class_b":10000000,
 "observability_ingest_gb":50,"observability_storage_gb_month":10,
}
# D1 peak storage is conservative, not a reconstruction of actual GB-month.
STORAGE={"d1_storage_gb","r2_standard_gb_month","observability_storage_gb_month"}
def stamp(v):
    if not isinstance(v,str):raise ValueError("timestamp")
    t=datetime.fromisoformat(v.replace("Z","+00:00"))
    if t.tzinfo is None:raise ValueError("timezone")
    return t.astimezone(timezone.utc)
def amount(x):
    if type(x) not in (int,float) or not math.isfinite(x) or x<0:raise ValueError("invalid meter")
    return x
def evaluate(snapshot,proposal,now):
    if snapshot.get("scope")!="entire_cloudflare_account" or snapshot.get("plan")!="workers_paid":raise ValueError("account scope or plan")
    start,end,at=(stamp(snapshot[k]) for k in ("cycle_start","cycle_end","as_of"))
    if not start<=at<=now<end or not 27*86400<=(end-start).total_seconds()<=32*86400:raise ValueError("billing period")
    if (now-at).total_seconds()>24*3600:raise ValueError("stale telemetry")
    observed=snapshot["meters"]
    if set(observed)!=set(LIMITS) or set(proposal)!=set(LIMITS):raise ValueError("missing or unsupported meter")
    elapsed=max((at-start).total_seconds(),86400)
    duration=(end-start).total_seconds()
    details={}
    for k,limit in LIMITS.items():
        used=amount(observed[k]);extra=amount(proposal[k])
        if k=="d1_storage_gb":baseline=used
        else:baseline=max(used,used*duration/elapsed)
        predicted=baseline+extra
        ratio=predicted/limit
        status="suspend_discretionary" if ratio>=.8 else "restrict_optional" if ratio>=.75 else "review" if ratio>=.6 else "normal"
        details[k]={"used":used,"included":limit,"projectedWithProposal":round(predicted,3),"ratio":round(ratio,6),"status":status}
    worst=max(v["ratio"] for v in details.values())
    return {"scope":"account_wide_preflight","snapshotAsOf":at.isoformat(),"decision":"allow_candidate" if worst<.6 else "review_required" if worst<.75 else "block_optional_expansion",
      "meters":details,"billingHardCap":False,"liveTelemetryVerified":False,"productionEnforcement":False}
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--snapshot",type=Path,required=True);p.add_argument("--proposal",type=Path,required=True)
    a=p.parse_args()
    try:
        for path in (a.snapshot,a.proposal):
            if path.stat().st_size>32768:raise ValueError("input bound")
        result=evaluate(json.loads(a.snapshot.read_text()),json.loads(a.proposal.read_text()),datetime.now(timezone.utc))
        print(json.dumps(result,sort_keys=True))
        return 0 if result["decision"]=="allow_candidate" else 2
    except (ValueError,TypeError,KeyError,OSError,OverflowError):
        print(json.dumps({"decision":"block_optional_expansion","reason":"missing_invalid_or_stale_account_usage","billingHardCap":False}))
        return 2
if __name__=="__main__":sys.exit(main())
