"""Reconcile reviewed filing expenditure candidates with existing SEC coverage.
Offline only: no admission into selected tags, publication, ranking or valuation.
"""
from pathlib import Path
from collections import Counter
import json,re
import nordl_sec_coverage_b03 as base

ROOT=base.ROOT
SCOPES={"property_equipment_and_intangibles_cash_purchases","gross_property_equipment_cash_purchases","issuer_reported_capital_expenditure"}

def review(root,as_of):
    seed,sha,_=base.load(root/"docs/research/b03-expenditure-review.json")
    base.require(seed["schemaVersion"]==1 and base.day(seed["reviewed"])<=as_of,"review version/date")
    report=base.audit(root,as_of)
    index={r["cik"]:r for r in report["issuers"]}
    out=[];seen=set()
    for entry in seed["issuers"]:
        cik=entry["cik"];acc=entry["accession"];scope=entry["scope"];filed=base.day(entry["filed"])
        base.require(cik in index and entry["listingId"] in index[cik]["listingIds"],"issuer mismatch")
        base.require(base.ACCESSION.fullmatch(acc) and filed<=as_of and scope in SCOPES,"review identity")
        prefix=f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-','')}/"
        base.require(entry["url"].startswith(prefix) and re.fullmatch(r"[a-z0-9-]+\.htm",entry["url"][len(prefix):]),"filing URL")
        doc,_,_=base.load(root/"data/sec-companyfacts"/(cik+".json"))
        for end,amount,ocf in entry["amounts"]:
            end_date=base.day(end);key=(cik,end,scope)
            base.require(key not in seen and end_date<filed and type(amount) is int and amount>=0 and type(ocf) is int,"candidate row")
            seen.add(key)
            periods=[p for p in index[cik]["periods"] if p["end"]==end and not p["overlapsOtherInterval"]]
            exact=[p for p in periods if "capex" in p["missing"]]
            candidates=[f for f in doc["records"].values() if f["tag"]=="NetCashProvidedByUsedInOperatingActivities" and f["unit"]=="USD" and f["accession"]==acc and f["filed"]==entry["filed"] and f["end"]==end and len(exact)==1 and f["start"]==exact[0]["start"]]
            matched=bool(candidates) and {f["value"] for f in candidates}=={ocf}
            status="review_candidate_ocf_matched" if matched else "review_candidate_unreconciled"
            out.append({"cik":cik,"listingId":entry["listingId"],"end":end,"scope":scope,"filing":entry["url"],"accession":acc,"status":status,"selectedCapexMissing":len(exact)==1,"cashFlowContextMatched":matched,"admitted":False})
    return {"schemaVersion":1,"reviewSha256":sha,"scope":"filing_candidate_metadata_only","rows":out,"counts":dict(Counter(x["status"] for x in out)),"normalizedStatements":False,"archiveWritten":False,"publicPublication":False}
if __name__=="__main__":
    import argparse
    from datetime import datetime,timezone
    p=argparse.ArgumentParser();p.add_argument("--as-of",required=True);a=p.parse_args()
    as_of=base.day(a.as_of);base.require(as_of<=datetime.now(timezone.utc).date(),"future audit")
    result=review(ROOT,as_of)
    print("B03_EXPENDITURE_REVIEW "+json.dumps({"rows":len(result["rows"]),"counts":result["counts"],"missingSelectedCapex":sum(x["selectedCapexMissing"] for x in result["rows"]),"admitted":sum(x["admitted"] for x in result["rows"]),"scope":result["scope"]},sort_keys=True))
