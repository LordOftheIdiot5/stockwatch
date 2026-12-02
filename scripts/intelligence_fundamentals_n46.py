"""N46i existing issuer fundamentals and indicative scanner research.

No external fetch, no public feed, no automatic price approval or ranking.
All output is for private review. Use the existing exact price join for
eligible valuations. Scanner references are scenario inputs only.
"""
import argparse
import json
import math
from datetime import date, datetime, timezone
from pathlib import Path
from intelligence_n46 import nav_scenario

def finite(v):
    return type(v) in (int,float) and math.isfinite(v)

def fundamental_profile(listing_id, record, as_of, issuer_by_listing):
    period=date.fromisoformat(record["asOf"])
    published=record.get("published")
    source=record["sourceUrl"]
    if not isinstance(source,str) or not source.startswith("https://"):
        raise ValueError("issuer source required")
    # Recover a missing publication date only from an exact, source-matched
    # issuer evidence record; never infer it from the reporting period.
    if not published:
        issuer=issuer_by_listing.get(listing_id,{})
        if issuer.get("sourceUrl")==source and issuer.get("periodEnd")==record["asOf"]:
            published=issuer.get("published")
    if not published or not period<=date.fromisoformat(published)<=as_of:
        raise ValueError("publication date not established")
    if (as_of-period).days>150 or "three months" not in record["period"]:
        raise ValueError("stale or unsupported reporting period")
    metrics=record["metrics"]
    if not isinstance(metrics,dict) or not all(finite(v) for v in metrics.values()):
        raise ValueError("invalid financial values")
    currency=record["currency"]
    if not isinstance(currency,str) or len(currency)!=3 or not currency.isupper():
        raise ValueError("invalid currency")
    result={"listingId":listing_id,"periodEnd":record["asOf"],"published":published,
            "currency":currency,"period":record["period"],"sourceUrl":source,
            "valuationStatus":"ttm_and_eligible_price_required","publication":"private_review_only"}
    revenue=metrics.get("revenue")
    op=metrics.get("operatingIncome")
    adj=metrics.get("adjustedOperatingIncome")
    if finite(revenue) and revenue>0 and finite(op):
        result["operatingMarginPct"]=round(100*op/revenue,4)
        if finite(adj):
            result["adjustedOperatingMarginPct"]=round(100*adj/revenue,4)
    if finite(op) and finite(adj):
        result["adjustmentDifference"]=adj-op
    if finite(metrics.get("eps")):
        result["quarterlyEps"]=metrics["eps"]
    # Quarterly EPS is not annualized; adjustment difference is not assumed
    # to be nonrecurring or deducted from net income.
    return result

def indicative_scanner_nav(issuer, companies, as_of):
    """Use a dated existing scanner value solely as an internal scenario."""
    if issuer.get("model")!="shipping_nav":
        return {"status":"per_share_financials_required"}
    rows=[r for r in companies if r.get("ticker")==issuer["listingId"]]
    if len(rows)!=1:
        return {"status":"missing_or_ambiguous_scanner_reference"}
    r=rows[0]
    venues={"XCSE":"Copenhagen","XOSL":"Oslo","XSTO":"Stockholm","XHEL":"Helsinki"}
    try:
        d=date.fromisoformat(r["date"])
        observed=datetime.fromisoformat(r["priceObservedAt"])
        if (r.get("currency")!=issuer["currency"] or r.get("exchange")!=venues.get(issuer["mic"])
            or r.get("priceStatus")!="reported" or not finite(r.get("close")) or r["close"]<=0
            or observed.tzinfo is None or observed.astimezone(timezone.utc).date()>as_of
            or observed.date()<d or not 0<=(as_of-d).days<=2
            or d<date.fromisoformat(issuer["published"])):
            return {"status":"ineligible_scanner_reference"}
        scenario=nav_scenario(price=r["close"],nav=issuer["facts"]["navDkkPerShare"],
            price_date=r["date"],nav_date=issuer["periodEnd"],currency=r["currency"],
            nav_currency=issuer["currency"],as_of=as_of,price_source="data/signals.json (scanner reference)",
            nav_source=issuer["sourceUrl"])
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return {"status":"invalid_scanner_reference"}
    return {"status":"indicative_scenario_only","listingId":issuer["listingId"],
            "observedAt":r["priceObservedAt"],"scenario":scenario,
            "notice":"Legacy scanner ticker and venue match; not independently validated exact trade identity or official close. Not eligible for ranking or public publication."}

def research_report(fundamentals, signals, issuers, as_of):
    by_listing={r["listingId"]:r for r in issuers}
    if len(by_listing)!=len(issuers):
        raise ValueError("duplicate issuer listing")
    profiles,invalid=[],[]
    for listing,record in sorted(fundamentals["companies"].items()):
        try:
            profiles.append(fundamental_profile(listing,record,as_of,by_listing))
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
            invalid.append(listing)
    scenarios=[{"symbol":r["symbol"],**indicative_scanner_nav(r,signals["companies"],as_of)} for r in issuers]
    return {"asOf":as_of.isoformat(),"profiles":profiles,"invalidProfiles":invalid,
            "issuerScenarios":scenarios,"uniqueResearchListings":len(set(by_listing)|{r["listingId"] for r in profiles}),
            "publication":"private_review_only","rankedCompanies":0}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("fundamentals","signals","issuers"):
        p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--as-of",type=date.fromisoformat,required=True)
    a=p.parse_args()
    def read(path):
        return json.loads(path.read_text(encoding="utf-8"))
    report=research_report(read(a.fundamentals),read(a.signals),read(a.issuers),a.as_of)
    print(json.dumps(report,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
