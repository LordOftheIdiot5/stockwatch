"""One-shot Nordic ESMA/OpenFIGI identity bridge to Nasdaq schema diagnostics.

No raw trade or candidate identity export, no publication, no persistent archive.
The baseline is reference evidence only; never proof of current trading status.
"""
from collections import Counter
import json
from urllib.error import HTTPError, URLError
from time import sleep
from listing_identity_batch import run as identity_run
from exchange_identity import valid_isin
from research_coverage import valid_figi
from nasdaq_delayed_display_pilot import inspect_sample
from nasdaq_private_csv_probe import fetch_exact, MAX_BYTES
from delayed_exchange import NAS_PORTALS, nasdaq_links

MIC_CURRENCY={"XSTO":"SEK","XCSE":"DKK","XHEL":"EUR"}
MAX_TARGETS=500
MAX_FILES=3

def retry_read(url,limit,fetch=fetch_exact,pause=sleep):
    try:
        return fetch(url,limit)
    except HTTPError as exc:
        # Respect throttling; never retry a denied request.
        if exc.code not in (500,502,503,504) or (exc.headers and exc.headers.get("Retry-After")):
            raise
    except (TimeoutError,ConnectionError,URLError):
        pass
    pause(3)
    return fetch(url,limit)

def target_map(candidates):
    if not isinstance(candidates,list) or len(candidates)>MAX_TARGETS:
        raise ValueError("Invalid candidate batch")
    targets={}
    listing_ids=set()
    by_mic=Counter()
    excluded=Counter()
    for r in candidates:
        mic=r.get("mic")
        if (mic not in MIC_CURRENCY or not valid_isin(r.get("isin"))
                or not valid_figi(r.get("figi"))
                or r.get("status")!="exact_candidate_join"
                or r.get("reviewRequired") is not True
                or r.get("pricePublicationAllowed") is not False):
            raise ValueError("Invalid reference candidate")
        ident=r.get("listingId")
        pair=(r["isin"],mic)
        if not isinstance(ident,str) or not ident or ident in listing_ids or pair in targets:
            raise ValueError("Ambiguous listing identity")
        listing_ids.add(ident)
        # Only the normal venue currency in this first diagnostic.
        # Other currency listings need explicit independent review.
        if r.get("currency")!=MIC_CURRENCY[mic]:
            excluded["nonpilot_currency"]+=1
            continue
        targets[pair]={"listingId":ident,"currency":r["currency"]}
        by_mic[mic]+=1
    return targets,dict(by_mic),dict(excluded)

def inspect_candidates(candidates,fetch=fetch_exact,pause=sleep):
    targets,by_mic,excluded=target_map(candidates)
    out={"status":"not_checked","candidateTargets":len(targets),
         "byMic":by_mic,"excluded":excluded,"discoveredFiles":0,
         "sampledFiles":0,"samples":[],"publicPublication":False,
         "retentionEnabled":False,"currentStateEstablished":False}
    if not targets:
        out["status"]="no_eligible_targets";return out
    def read(url):
        return retry_read(url,MAX_BYTES,fetch,pause)
    try:
        links=nasdaq_links(read(NAS_PORTALS["nordic"]),"nordic")
    except (HTTPError,URLError,TimeoutError,ConnectionError,OSError,ValueError) as exc:
        out.update(status="portal_unavailable",errorType=type(exc).__name__)
        return out
    out["discoveredFiles"]=len(links)
    if not links:
        out["status"]="no_advertised_files";return out
    for url in links[-MAX_FILES:]:
        try:
            report=inspect_sample(read(url),targets)
            out["samples"].append({"status":"candidate_schema_observed",
                                   "rowCount":report["row_count"],
                                   "malformedRows":report["malformed_row_count"],
                                   "headerSha256":report["headerSha256"],
                                   "missingRequiredRoles":report["missingRequiredRoles"],
                                   "matchedCandidateListings":report["matchedPilotListings"],
                                   "matchCounts":report["matchCounts"]})
            out["sampledFiles"]+=1
        except (HTTPError,URLError,TimeoutError,ConnectionError,OSError,ValueError) as exc:
            out["samples"].append({"status":"sample_unavailable","errorType":type(exc).__name__})
        pause(1)
    out["status"]="candidate_samples_observed" if out["sampledFiles"] else "no_validated_samples"
    # Counts in separate minute files can overlap: never sum unique listings.
    return out

def main(run=identity_run):
    # Reuse the reviewed exact ESMA -> OpenFIGI batch. Its existing private
    # retention option remains disabled here; only aggregate counts are logged.
    return run("nordic",retain_private=False,inspect_candidates=inspect_candidates)

if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        print("NASDAQ_IDENTITY_BRIDGE_FAILED "+type(exc).__name__,flush=True)
        raise SystemExit(1) from None
