"""Aggregate-only private Euronext reference reconciliation against live missing IDs."""
import argparse,json,os
from collections import Counter
from datetime import datetime,timezone
from pathlib import Path
from euronext_daily_receipt import candidates_for_queue,RECEIPT_SHA
from euronext_reference_refresh import current_reference
from oslo_source_identities_n59c import load,daily_queue,ROOT
from lseg_current_n75 import storage_client

def audit(report,queue,doc,now):
    if report.get("scope")!="expanded_current_only_coverage_metadata" or report.get("summaryVerification",{}).get("exactQueueMatch") is not True:
        raise ValueError("verified live coverage required")
    if type(report.get("remaining")) is not int or not isinstance(report.get("missing"),list) or len(report["missing"])!=report["remaining"]:
        raise ValueError("missing count")
    missing={r["id"]:r for r in report["missing"]}
    if len(missing)!=report["remaining"]:raise ValueError("duplicate missing")
    stamp=datetime.fromisoformat(report["observedAt"])
    if stamp.tzinfo is None or not 0<=(now-stamp).total_seconds()<=900:raise ValueError("stale live report")
    candidates=candidates_for_queue(queue,doc,now.date())
    matches=[r for r in candidates if r["listingId"] in missing and r["mic"]==missing[r["listingId"]]["mic"]]
    hits={r["listingId"] for r in matches}
    unresolved={i for i,r in missing.items() if not r["identityMappingAvailable"]}
    return {"remaining":len(missing),"referenceDate":doc["sourceDate"],"verifiedPrivateCandidates":len(candidates),
        "privateCandidatesInMissingQueue":len(hits),"publiclyUnmappedWithPrivateCandidate":len(hits&unresolved),
        "publiclyUnmappedWithoutPrivateCandidate":len(unresolved-hits),"byMic":dict(Counter(r["mic"] for r in matches)),
        "referenceReadbackVerified":True,"priceAcquisition":False,"publicMappingExport":False}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report",required=True,type=Path)
    args=parser.parse_args()
    env=dict(os.environ)
    if env.get("GITHUB_REF")!="refs/heads/main" or env.get("GITHUB_EVENT_NAME") not in {"push","schedule","workflow_dispatch"}:
        raise ValueError("trusted main required")
    client=storage_client(env)
    now=datetime.now(timezone.utc)
    doc=current_reference(client,RECEIPT_SHA,now)
    queue=json.loads((ROOT/"data/price-source-queue-v1.json").read_text())
    inventory=load(json.loads((ROOT/"data/listing-coverage-v1.json").read_text())["records"])
    result=audit(json.loads(args.report.read_text()),daily_queue(queue,inventory),doc,now)
    print("CF01_PRIVATE_EURONEXT_RECONCILIATION "+json.dumps(result,sort_keys=True),flush=True)

if __name__=="__main__":
    try:main()
    except Exception as exc:
        print("CF01_PRIVATE_EURONEXT_RECONCILIATION_FAILED "+type(exc).__name__,flush=True)
        raise SystemExit(1) from None
