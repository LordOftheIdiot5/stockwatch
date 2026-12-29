"""N101: lossless source-vintage financial history, review only.

Keep original US-GAAP tags, units, accession, filing dates and period scope.
No inferred quarters, mixed-filing ratios, total debt or valuation.
"""
import json, math, re, sqlite3, hashlib
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
AS_OF=date(2026,12,5)
MONEY={"RevenueFromContractWithCustomerExcludingAssessedTax","Revenues","SalesRevenueNet","NetIncomeLoss","OperatingIncomeLoss","Assets","Liabilities","StockholdersEquity","CashAndCashEquivalentsAtCarryingValue","NetCashProvidedByUsedInOperatingActivities","PaymentsToAcquirePropertyPlantAndEquipment","LongTermDebtCurrent","LongTermDebtNoncurrent"}
STOCK={"Assets","Liabilities","StockholdersEquity","CashAndCashEquivalentsAtCarryingValue","LongTermDebtCurrent","LongTermDebtNoncurrent","CommonStockSharesOutstanding"}
REV=("RevenueFromContractWithCustomerExcludingAssessedTax","Revenues","SalesRevenueNet")
def parse_date(s):
    if not isinstance(s,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",s):raise ValueError("date")
    return date.fromisoformat(s)
def scope(x):
    end=parse_date(x["end"]); filed=parse_date(x["filed"])
    if end>filed:raise ValueError("filing precedes period")
    if x.get("start") is None:return "instant"
    days=(end-parse_date(x["start"])).days+1
    if days<=0:raise ValueError("duration")
    if 350<=days<=380 and x["form"]=="10-K":return "annual"
    if 75<=days<=105 and x["form"] in {"10-Q","10-K"}:return "direct-quarter"
    return "other-duration"
def source_url(cik,acc):
    if not re.fullmatch(r"\d{10}-\d{2}-\d{6}",acc):raise ValueError("accession")
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-','')}/{acc}-index.htm"
def validate(cik,x,as_of):
    s=scope(x)
    if x["sourceUrl"]!=source_url(cik,x["accession"]):raise ValueError("source URL")
    if not isinstance(x["tag"],str) or not isinstance(x["unit"],str) or x["form"] not in {"10-K","10-Q","10-K/A","10-Q/A"}:raise ValueError("tag or form")
    if type(x["value"]) not in (int,float) or not math.isfinite(x["value"]):raise ValueError("value")
    return s if parse_date(x["filed"])<=as_of else "future"
def pick(xs,tag,unit,start,end):
    values={x["value"] for x in xs if x["tag"]==tag and x["unit"]==unit and x.get("start")==start and x["end"]==end}
    return next(iter(values)) if len(values)==1 else None
def review(cik,records,as_of):
    filings=defaultdict(list);counts=Counter()
    for key,x in records.items():
        s=validate(cik,x,as_of);counts[s]+=1
        if s!="future":filings[(x["accession"],x["filed"],x["form"])].append(x)
    result=[]
    for (acc,filed,form),xs in sorted(filings.items()):
        periods=sorted({(x["start"],x["end"],scope(x)) for x in xs if scope(x) in {"annual","direct-quarter"}})
        for start,end,kind in periods:
            available=[(tag,pick(xs,tag,"USD",start,end)) for tag in REV]
            # Multiple revenue concepts may describe different scopes: do not choose when inconsistent.
            values={v for _,v in available if v is not None}
            revenue=next(iter(values)) if len(values)==1 and next(iter(values))>=0 else None
            metric={k:pick(xs,t,"USD",start,end) for k,t in {"operatingIncome":"OperatingIncomeLoss","netIncome":"NetIncomeLoss","operatingCashFlow":"NetCashProvidedByUsedInOperatingActivities","capex":"PaymentsToAcquirePropertyPlantAndEquipment"}.items()}
            metric["dilutedEps"]=pick(xs,"EarningsPerShareDiluted","USD/shares",start,end)
            balance={t:pick(xs,t,"shares" if t=="CommonStockSharesOutstanding" else "USD",None,end) for t in sorted(STOCK)}
            if revenue is None and all(v is None for v in metric.values()):continue
            ocf,cap=metric["operatingCashFlow"],metric["capex"]
            result.append({"cik":cik,"accession":acc,"filed":filed,"form":form,"start":start,"end":end,"kind":kind,"currency":"USD","source":source_url(cik,acc),"revenue":revenue,"revenueTags":[t for t,v in available if v is not None],"revenueConflict":len(values)>1,**metric,"operatingMarginPct":100*metric["operatingIncome"]/revenue if revenue and metric["operatingIncome"] is not None else None,"freeCashFlow":ocf-cap if ocf is not None and cap is not None and cap>=0 else None,"balance":balance})
    return result,dict(counts)
def main():
    out=Path("n101-financial-review");out.mkdir(exist_ok=True)
    dbpath=out/"financial.sqlite"
    if dbpath.exists():raise ValueError("existing review")
    db=sqlite3.connect(dbpath);db.execute("PRAGMA foreign_keys=ON")
    db.executescript("CREATE TABLE issuer(cik TEXT PRIMARY KEY, listing_ids TEXT, source_sha256 TEXT);CREATE TABLE raw_fact(cik TEXT REFERENCES issuer(cik), fact_key TEXT, raw_json TEXT, scope TEXT, PRIMARY KEY(cik,fact_key));CREATE TABLE financial_period(cik TEXT REFERENCES issuer(cik), accession TEXT, filed TEXT, period_start TEXT, period_end TEXT, kind TEXT, raw_json TEXT, PRIMARY KEY(cik,accession,filed,period_start,period_end,kind));")
    idx=json.loads((ROOT/"data/sec-companyfacts/index.json").read_text())
    summary=[];all_periods=[];totals=Counter()
    for cik,meta in sorted(idx["issuers"].items()):
        if not re.fullmatch(r"\d{10}",cik) or meta["path"]!=f"data/sec-companyfacts/{cik}.json":raise ValueError("identity path")
        if meta["status"]!="ok":continue
        raw=(ROOT/meta["path"]).read_bytes();doc=json.loads(raw)
        if doc["cik"]!=cik or doc["taxonomy"]!="us-gaap" or len(doc["records"])!=meta["records"]:raise ValueError("issuer receipt")
        rows,counts=review(cik,doc["records"],AS_OF)
        db.execute("INSERT INTO issuer VALUES(?,?,?)",(cik,json.dumps(meta["listingIds"]),hashlib.sha256(raw).hexdigest()))
        for key,x in doc["records"].items():
            db.execute("INSERT INTO raw_fact VALUES(?,?,?,?)",(cik,key,json.dumps(x,sort_keys=True),validate(cik,x,AS_OF)))
        stored={k:json.loads(v) for k,v in db.execute("SELECT fact_key,raw_json FROM raw_fact WHERE cik=?",(cik,))}
        if stored!=doc["records"]:raise ValueError("raw roundtrip")
        for x in rows:db.execute("INSERT INTO financial_period VALUES(?,?,?,?,?,?,?)",(cik,x["accession"],x["filed"],x["start"],x["end"],x["kind"],json.dumps(x,sort_keys=True)))
        annual=[x for x in rows if x["kind"]=="annual"];quarter=[x for x in rows if x["kind"]=="direct-quarter"]
        distinct=lambda a:len({(x["start"],x["end"]) for x in a if x["revenue"] is not None})
        receipt={"cik":cik,"listingIds":meta["listingIds"],"rawFacts":len(doc["records"]),"scopeCounts":counts,"annualVintageRows":len(annual),"quarterVintageRows":len(quarter),"distinctAnnualRevenuePeriods":distinct(annual),"distinctQuarterRevenuePeriods":distinct(quarter),"annualFCFPeriods":len({(x["start"],x["end"]) for x in annual if x["freeCashFlow"] is not None}),"revenueConflictRows":sum(x["revenueConflict"] for x in rows)}
        summary.append(receipt);all_periods.extend(rows)
    db.commit()
    if db.execute("PRAGMA integrity_check").fetchall()!=[("ok",)] or db.execute("PRAGMA foreign_key_check").fetchall():raise ValueError("integrity")
    db.close()
    report={"asOf":AS_OF.isoformat(),"issuers":len(summary),"rawFacts":sum(x["rawFacts"] for x in summary),"annualVintageRows":sum(x["annualVintageRows"] for x in summary),"quarterVintageRows":sum(x["quarterVintageRows"] for x in summary),"distinctAnnualRevenuePeriods":sum(x["distinctAnnualRevenuePeriods"] for x in summary),"distinctQuarterRevenuePeriods":sum(x["distinctQuarterRevenuePeriods"] for x in summary),"issuersWithAnnualRevenue":sum(x["distinctAnnualRevenuePeriods"]>0 for x in summary),"issuersWithDirectQuarterRevenue":sum(x["distinctQuarterRevenuePeriods"]>0 for x in summary),"issuersWithAnnualFCF":sum(x["annualFCFPeriods"]>0 for x in summary),"revenueConflictRows":sum(x["revenueConflictRows"] for x in summary),"publicPublication":False,"valuationCalculated":False,"databaseSha256":hashlib.sha256(dbpath.read_bytes()).hexdigest()}
    (out/"coverage.json").write_text(json.dumps({"summary":report,"issuers":summary},indent=2)+"\n")
    print("N101_FINANCIAL_REVIEW "+json.dumps(report),flush=True)
if __name__=="__main__":main()
