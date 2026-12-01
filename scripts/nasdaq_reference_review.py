"""Reference-only review of exact ESMA/OpenFIGI candidates against Nordic display targets.
No trades, public artifact, quote archive, or publication. Private reference
receipt uses the existing listing_identity_r2 path; candidate state is unchanged.
"""
import json
from collections import Counter,defaultdict
from pathlib import Path
from exchange_identity import valid_isin
from research_coverage import valid_figi
from listing_identity_batch import run,ROOT

CCY={"XSTO":"SEK","XHEL":"EUR","XCSE":"DKK"}

def read(root,path):return json.loads((root/path).read_text(encoding="utf-8"))

def inventory(root):
    rows=read(root,"data/listing-coverage-v1.json")["records"]
    ref={ "ref:"+r["id"]:r["symbol"] for r in read(root,"data/research-targets.json")["targets"]}
    ref.update({"registry:"+r["mic"]+":"+r["figi"]:r["ticker"] for r in read(root,"data/research-expansion.json")["records"]})
    return rows,ref

def review(candidates,rows,symbols,fixed,require_missing=True):
    existing={r["listingId"]:r for r in fixed}
    known={r["id"]:r for r in rows}
    pairs=defaultdict(set)
    counts=Counter()
    admitted=[]
    for r in candidates:
        ident=r["listingId"];mic=r["mic"];isin=r["isin"];pair=(isin,mic)
        if not valid_isin(isin) or not valid_figi(r.get("figi")) or mic not in CCY or r.get("status")!="exact_candidate_join" or r.get("reviewRequired") is not True or r.get("pricePublicationAllowed") is not False:
            raise ValueError("unexpected source candidate")
        current=known.get(ident)
        if not current or current.get("mic")!=mic or current.get("figi")!=r["figi"] or (require_missing and current.get("priceStatus")!="missing"):
            counts["inventory_mismatch"]+=1;continue
        if current.get("isin") and current["isin"]!=isin:raise ValueError("ISIN conflict")
        if r.get("currency")!=CCY[mic]:
            counts["nonstandard_currency"]+=1;continue
        symbol=symbols.get(ident)
        if not isinstance(symbol,str) or not symbol.strip() or len(symbol)>40:
            counts["symbol_not_resolved"]+=1;continue
        if ident in existing:
            prior=existing[ident]
            if (prior["isin"],prior["mic"],prior["currency"],prior["symbol"])!=(isin,mic,r["currency"],symbol):raise ValueError("conflict with existing display mapping")
            counts["existing_mapping_confirmed"]+=1
        else:counts["additional_candidate"]+=1
        pairs[pair].add(ident)
        admitted.append({"listingId":ident,"mic":mic,"isin":isin,"symbol":symbol,"currency":r["currency"]})
    for r in fixed:pairs[(r["isin"],r["mic"])].add(r["listingId"])
    if any(len(ids)!=1 for ids in pairs.values()) or len({r["listingId"] for r in admitted})!=len(admitted):
        raise ValueError("ambiguous combined identity")
    return {"candidateRows":len(admitted),"byMic":dict(Counter(r["mic"] for r in admitted)),"counts":dict(counts),"publicPublication":False}

def main():
    rows,symbols=inventory(ROOT)
    fixed=read(ROOT,"scripts/nasdaq_official_csv_targets.json")["records"]
    def inspect(candidates):return review(candidates,rows,symbols,fixed)
    result=run("nordic",retain_private=True,inspect_candidates=inspect)
    if not result.get("readbackVerified"):raise ValueError("private reference receipt not verified")
if __name__=="__main__":
    try:main()
    except Exception as exc:
        print("NASDAQ_REFERENCE_REVIEW_FAILED "+type(exc).__name__,flush=True)
        raise SystemExit(1) from None
