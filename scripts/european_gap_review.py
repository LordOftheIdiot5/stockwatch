"""Advance the non-Nasdaq price gaps using existing official reference and trade adapters.

One-shot review only: retain verified identity receipts in existing private R2.
Euronext report observations are ephemeral; no new quote rights or publication.
"""
import argparse,json
from collections import Counter
from listing_identity_batch import run,ROOT,eligible
from exchange_identity import valid_isin
from delayed_exchange import HTTPError
from euronext_price_stage import inspect as stage
from research_coverage import valid_figi

def plan(queue,group):
    if group not in ("euronext","other"):raise ValueError("unexpected review group")
    rows=queue["queues"][group]["records"]
    ids=[r["id"] for r in rows]
    if len(set(ids))!=len(ids):raise ValueError("duplicate inventory")
    expected=eligible(queue,group)
    return {"missingPrices":len(rows),"knownExactPairs":sum(valid_isin(r.get("isin")) for r in rows),
            "missingISINWithFIGI":len(expected),"missingISINWithoutFIGI":sum(not valid_isin(r.get("isin")) and not valid_figi(r.get("figi")) for r in rows),
            "byVenue":dict(Counter(r["mic"] for r in rows))}

def execute(queue,group,resolve=run,stage_prices=stage):
    scope=plan(queue,group);retained=[]
    def inspect(candidates):
        expected=eligible(queue,group)
        for r in candidates:
            if expected.get(r["listingId"])!=(r["figi"],r["mic"]) or not valid_isin(r["isin"]):raise ValueError("candidate out of scope")
        if len({r["listingId"] for r in candidates})!=len(candidates):raise ValueError("duplicate match")
        retained.extend(candidates)
        return {"exactCandidates":len(candidates),"publication":False}
    result=resolve(group,retain_private=True,inspect_candidates=inspect)
    if result.get("readbackVerified") is not True or result.get("retainedCandidateRecords")!=len(retained):
        raise ValueError("reference readback not verified")
    output={"group":group,**scope,"newIdentityCandidates":len(retained),"referenceReceiptVerified":True,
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

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--group",choices=("euronext","other"),required=True)
    a=p.parse_args()
    try:
        queue=json.loads((ROOT/"data/price-source-queue-v1.json").read_text())
        print("EUROPEAN_GAP_REVIEW "+json.dumps(execute(queue,a.group),sort_keys=True),flush=True)
    except Exception as e:
        print("EUROPEAN_GAP_REVIEW_FAILED "+type(e).__name__,flush=True)
        raise SystemExit(1) from None

if __name__=="__main__":main()
