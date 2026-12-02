"""N46i exact listing and dated price join; offline, no quote acquisition."""
from datetime import date, datetime, timezone
import math
import argparse
import json
from pathlib import Path
from intelligence_valuation_n46 import evaluate_issuer
from intelligence_n46 import nav_scenario

def valid_number(x):
    return type(x) in (int,float) and math.isfinite(x) and x>0

def join_price(issuer, observations, as_of):
    """Match only explicitly reviewed observations; absence is not zero value."""
    matches=[p for p in observations if p.get("isin")==issuer["isin"] and p.get("mic")==issuer["mic"]]
    if not matches:
        return {"status":"price_input_required"}
    good=[]
    for p in matches:
        try:
            d=date.fromisoformat(p["priceDate"])
            observed=datetime.fromisoformat(p["observedAt"])
            if observed.tzinfo is None or observed.astimezone(timezone.utc).date()>as_of or observed.date()<d:
                continue
            if (not 0<=(as_of-d).days<=7 or d<date.fromisoformat(issuer["published"])
                or p.get("currency")!=issuer["currency"] or not valid_number(p.get("price"))
                or p.get("identityStatus")!="exact_isin_mic" or p.get("reviewStatus")!="approved"
                or p.get("useScope")!="private_valuation" or p.get("priceType") not in ("official_close","delayed_trade")
                or not p.get("sourceUrl","").startswith("https://")):
                continue
            good.append((d,observed,p))
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
            continue
    if not good:
        return {"status":"no_eligible_price"}
    latest=max((d,t) for d,t,p in good)
    rows=[p for d,t,p in good if (d,t)==latest]
    if len({(p["price"],p["priceType"]) for p in rows})!=1:
        return {"status":"ambiguous_latest_price"}
    p=min(rows,key=lambda x:x["sourceUrl"])
    out={"status":"eligible_price_matched","priceType":p["priceType"],"priceDate":p["priceDate"],
         "publication":"private_review_only"}
    if issuer["model"]=="shipping_nav":
        out["navComparison"]=nav_scenario(price=p["price"],nav=issuer["facts"]["navDkkPerShare"],
            price_date=p["priceDate"],nav_date=issuer["periodEnd"],currency=p["currency"],
            nav_currency=issuer["currency"],as_of=as_of,price_source=p["sourceUrl"],
            nav_source=issuer["sourceUrl"])
    else:
        out["valuationStatus"]="comparable_per_share_financials_required"
    return out

def coverage_report(listings, issuers, observations, as_of):
    rows=listings["records"]
    ids=[r["id"] for r in rows]
    if len(set(ids))!=len(ids):
        raise ValueError("duplicate listing ID")
    if len({(r["isin"],r["mic"]) for r in issuers})!=len(issuers):
        raise ValueError("duplicate issuer identity")
    results=[]
    for r in issuers:
        if r["listingId"] not in ids:
            results.append({"symbol":r["symbol"],"status":"outside_universe"})
            continue
        listing=next(x for x in rows if x["id"]==r["listingId"])
        if any(listing.get(k) and listing[k]!=r[k] for k in ("isin","mic")):
            results.append({"symbol":r["symbol"],"status":"listing_identity_conflict"})
            continue
        try:
            evaluate_issuer(r,as_of)
            result=join_price(r,observations,as_of)
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
            result={"status":"invalid_issuer_or_valuation"}
        results.append({"symbol":r["symbol"],"listingId":r["listingId"],**result})
    return {"asOf":as_of.isoformat(),"universe":len(rows),
        "datedPriceRows":sum(bool(r.get("priceDate")) for r in rows),
        "fundamentalsFlagged":sum(r.get("fundamentalsAvailable") is True for r in rows),
        "pilotIssuerRecords":len(issuers),
        "eligiblePriceMatches":sum(r["status"]=="eligible_price_matched" for r in results),
        "navComparisons":sum("navComparison" in r for r in results),
        "results":results,"publication":"private_review_only",
        "notice":"Coverage flags are not validated valuation inputs. No ranking across different valuation models."}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--listing-file",type=Path,required=True)
    parser.add_argument("--issuer-file",type=Path,required=True)
    parser.add_argument("--price-file",type=Path,help="Authorized local reviewed observations only")
    parser.add_argument("--as-of",type=date.fromisoformat,required=True)
    a=parser.parse_args()
    def read(p):
        return json.loads(p.read_text(encoding="utf-8"))
    report=coverage_report(read(a.listing_file),read(a.issuer_file),read(a.price_file) if a.price_file else [],a.as_of)
    print(json.dumps(report,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
