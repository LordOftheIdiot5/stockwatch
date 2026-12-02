"""Advance the non-Nasdaq price gaps using existing official reference and trade adapters.

One-shot review only: retain verified identity receipts in existing private R2.
Euronext report observations are ephemeral; no new quote rights or publication.
"""
import argparse,json
from collections import Counter
from listing_identity_batch import run,ROOT,eligible,VENUES
from exchange_identity import valid_isin
from delayed_exchange import HTTPError
from euronext_price_stage import inspect as stage
from research_coverage import valid_figi

def selected_targets(queue,group,venue=None):
    if group not in ("euronext","other"):raise ValueError("unexpected review group")
    if venue is not None and (group!="other" or venue not in VENUES[group]):
        raise ValueError("unexpected venue")
    return {k:v for k,v in eligible(queue,group).items() if venue is None or v[1]==venue}

def plan(queue,group,venue=None):
    expected=selected_targets(queue,group,venue)
    rows=[r for r in queue["queues"][group]["records"] if venue is None or r["mic"]==venue]
    ids=[r["id"] for r in rows]
    if len(set(ids))!=len(ids):raise ValueError("duplicate inventory")
    return {"missingPrices":len(rows),"knownExactPairs":sum(valid_isin(r.get("isin")) for r in rows),
            "missingISINWithFIGI":len(expected),"missingISINWithoutFIGI":sum(not valid_isin(r.get("isin")) and not valid_figi(r.get("figi")) for r in rows),
            "byVenue":dict(Counter(r["mic"] for r in rows))}

def execute(queue,group,resolve=run,stage_prices=stage,venue=None):
    scope=plan(queue,group,venue);retained=[]
    expected=selected_targets(queue,group,venue)
    def inspect(candidates):
        for r in candidates:
            if expected.get(r["listingId"])!=(r["figi"],r["mic"]) or not valid_isin(r["isin"]):raise ValueError("candidate out of scope")
        if len({r["listingId"] for r in candidates})!=len(candidates):raise ValueError("duplicate match")
        retained.extend(candidates)
        return {"exactCandidates":len(candidates),"publication":False}
    args={"retain_private":True,"inspect_candidates":inspect}
    if venue is not None:args["targets_override"]=expected
    result=resolve(group,**args)
    if result.get("readbackVerified") is not True or result.get("retainedCandidateRecords")!=len(retained):
        raise ValueError("reference readback not verified")
    output={"group":group,"venue":venue,**scope,"newIdentityCandidates":len(retained),"referenceReceiptVerified":True,
            "receiptKey":result.get("receiptKey"),
            "byMatchedVenue":dict(Counter(r["mic"] for r in retained)),"publishedPrices":0}
    if group=="euronext":
        # Reuse the current condition-aware stage; never store the raw ZIP or quotes.
        # Source errors do not erase the already verified reference receipt.
        try:
            s=stage_prices(queue,retained)
            output.update(tradeStage="observed" if s["ephemeralDatedObservations"] else "no_eligible_observations",
                          ephemeralDatedObservations=s["ephemeralDatedObservations"],
                          eligibleTradeListings=s["eligibleListings"])
        except HTTPError as e:
            output.update(tradeStage="http_error",httpStatus=e.code)
        except Exception as e:
            output.update(tradeStage="unavailable",errorType=type(e).__name__)
    else:output["tradeStage"]="not_authorized_for_this_review"
    return output

SAFE_ERRORS={
    "scoped key cap exceeded; narrow venue group":"venue_key_cap",
    "combined key cap exceeded; narrow venue group":"combined_key_cap",
    "invalid scoped reference fields":"invalid_reference_fields",
    "no exact candidate matches":"no_exact_matches",
    "no eligible queue listings":"no_eligible_listings",
    "invalid baseline manifest":"invalid_manifest",
    "Incomplete mapping response":"incomplete_mapping_response",
    "candidate differs from queue":"candidate_mismatch",
    "reference readback not verified":"readback_failed",
}
def failure_category(exc):
    if isinstance(exc,HTTPError):return "http_"+str(exc.code)
    if isinstance(exc,ValueError):return SAFE_ERRORS.get(str(exc),"unclassified_value_error")
    return type(exc).__name__

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--group",choices=("euronext","other"),required=True)
    p.add_argument("--venue",choices=VENUES["other"])
    a=p.parse_args()
    try:
        queue=json.loads((ROOT/"data/price-source-queue-v1.json").read_text())
        print("EUROPEAN_GAP_REVIEW "+json.dumps(execute(queue,a.group,venue=a.venue),sort_keys=True),flush=True)
    except Exception as e:
        print("EUROPEAN_GAP_REVIEW_FAILED "+failure_category(e),flush=True)
        raise SystemExit(1) from None

if __name__=="__main__":main()
