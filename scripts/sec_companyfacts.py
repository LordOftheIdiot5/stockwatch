"""SEC Company Facts: selected as-filed issuer-level XBRL observations, not quotes."""
from __future__ import annotations
import json, os, time, math, re
from datetime import datetime, timezone, date, timedelta
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from sec_filings import CIK, EXCHANGES, ACCESSION, iso, load_seeds
ROOT=Path(__file__).resolve().parents[1]
DOCS="https://www.sec.gov/search-filings/edgar-application-programming-interfaces"
TAGS={"RevenueFromContractWithCustomerExcludingAssessedTax":"USD","Revenues":"USD","SalesRevenueNet":"USD","NetIncomeLoss":"USD","OperatingIncomeLoss":"USD","Assets":"USD","Liabilities":"USD","StockholdersEquity":"USD","CashAndCashEquivalentsAtCarryingValue":"USD","NetCashProvidedByUsedInOperatingActivities":"USD","PaymentsToAcquirePropertyPlantAndEquipment":"USD","EarningsPerShareDiluted":"USD/shares","CommonStockSharesOutstanding":"shares","LongTermDebtCurrent":"USD","LongTermDebtNoncurrent":"USD"}
FORMS={"10-K","10-Q","20-F","40-F","10-K/A","10-Q/A","20-F/A","40-F/A"}
MAX_BYTES=32*1024*1024
def day(s):
    try:
        d=date.fromisoformat(s)
        return d if d.isoformat()==s else None
    except (TypeError,ValueError):return None
def get(cik,agent):
    url=f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
    with urlopen(Request(url,headers={"User-Agent":agent,"Accept":"application/json"}),timeout=15) as res:
        if res.geturl()!=url:raise ValueError("unexpected_redirect")
        raw=res.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:raise ValueError("response_too_large")
    return json.loads(raw)
def parse(cik,payload,today):
    if str(payload.get("cik","")).zfill(10)!=cik:raise ValueError("cik_mismatch")
    taxonomy=payload.get("facts",{}).get("us-gaap",{})
    records={}
    for tag,unit in TAGS.items():
        for x in taxonomy.get(tag,{}).get("units",{}).get(unit,[]):
            end, filed=day(x.get("end")),day(x.get("filed"))
            start=day(x.get("start")) if x.get("start") else None
            acc=x.get("accn","");value=x.get("val")
            if not end or not filed or not end<=filed<=today or end<today-timedelta(days=365*6):continue
            if x.get("start") and (not start or start>end):continue
            if x.get("form") not in FORMS or not isinstance(acc,str) or not ACCESSION.fullmatch(acc):continue
            if type(value) not in (int,float) or not math.isfinite(value):continue
            key="|".join([tag,unit,str(start or ""),str(end),acc])
            row={"tag":tag,"unit":unit,"start":str(start) if start else None,"end":str(end),"filed":str(filed),"accession":acc,"form":x["form"],"value":value,"sourceUrl":f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-','')}/{acc}-index.htm"}
            if key in records and records[key]!=row:raise ValueError("conflicting_fact")
            records[key]=row
    return records

def with_grid_identity(root,index):
    """Expose one reviewed alias, without changing seed counts, request order or source clocks."""
    cik, primary, grid = "0001996810", "XNYS:GEV", "grid:XNYS:GEV"
    issuers = index.get("issuers", {})
    meta = issuers.get(cik)
    if not isinstance(meta,dict) or not isinstance(meta.get("listingIds"),list):
        return index
    ids=[key for key in meta["listingIds"] if key!=grid]
    if (index.get("schemaVersion")==1 and meta["listingIds"] in ([primary],[primary,grid])
            and meta.get("status")=="ok" and _verified_grid(root,issuers,cik,primary,grid)):
        ids.append(grid)
    if ids==meta["listingIds"]:
        return index
    return {**index,"issuers":{**issuers,cik:{**meta,"listingIds":ids}}}


def _verified_grid(root,issuers,cik,primary,grid):
    def unique(fields):
        obj=dict(fields)
        if len(obj)!=len(fields):
            raise ValueError("duplicate evidence")
        return obj
    def load(name):
        return json.loads((root/name).read_text(encoding="utf-8"),object_pairs_hook=unique)
    def one(rows):
        (item,)=rows
        return item
    def exact(r):
        return r.get("mic")=="XNYS" and r.get("symbol")=="GEV"
    try:
        seed=load("data/us-equity-seed.json")
        n50=load("docs/research/grid-equipment-companies-n50.json")
        listings=load("data/grid-listing-expansion-v1.json")
        directory=load("data/company-directory-v1.json")
        reg=load("data/onboarding-registry.json")
        if (any(doc.get("schemaVersion")!=1 for doc in (seed,n50,listings)) or directory.get("schema")!=1
            or n50.get("reviewed")!="2026-12-02" or listings.get("reviewed")!="2026-12-04"
            or type(reg.get("generation")) is not int or reg["generation"]<1
            or reg.get("signed") is not True or directory["generation"]!=reg["generation"]
            or directory["payloadHash"]!=reg["payloadHash"] or not re.fullmatch("[0-9a-f]{64}",reg["payloadHash"])):
            return False
        base=one(r for r in seed["records"] if exact(r) or r.get("id")==primary or r.get("cik")==cik)
        evidence=one(r for r in n50["records"] if exact(r) or r.get("id")==grid or r.get("secCik")==cik)
        security=one(r for r in listings["records"] if exact(r) or r.get("id")==grid or r.get("isin")=="US36828A1016")
        issuer=one(r for r in directory["companies"] if r["id"]==grid or grid in r["listingIds"] or primary in r["listingIds"]
                   or "listing:"+primary in r.get("members",[]) or r.get("isin")=="US36828A1016")
        if any(k!=cik and {primary,grid}.intersection(r["listingIds"]) for k,r in issuers.items()):
            return False
        accession="0001996810-26-000015"
        folder="https://www.sec.gov/Archives/edgar/data/1996810/000199681026000015/"
        filing=folder+"gev-20251231.htm"
        meta=issuers[cik]
        rel=f"data/sec-companyfacts/{cik}.json"
        if meta.get("path")!=rel:
            return False
        doc=load(rel)
        fact=doc["records"]["Assets|USD||2025-12-31|"+accession]
        if one(r for r in doc["records"].values() if r.get("tag")=="Assets" and r.get("unit")=="USD"
               and r.get("accession")==accession and r.get("end")=="2025-12-31" and r.get("start") is None) is not fact:
            return False
        return (all(exact(r) for r in (base,evidence,security))
            and base["id"]==primary and base["cik"]==evidence["secCik"]==doc["cik"]==cik
            and base["sourceUrl"]=="https://www.sec.gov/files/company_tickers_exchange.json"
            and base["identityStatus"]=="sec_ticker_exchange_association"
            and evidence["identityStatus"]=="issuer_filing_ticker_venue_confirmed"
            and security["isinEvidence"]=="filed_fund_security_reference"
            and security["isinReviewed"]=="2026-12-04"
            and security["isinSource"]=="https://www.sec.gov/Archives/edgar/data/1722388/000200032426006514/xslFormNPORT-P_X01/primary_doc.xml"
            and security["identityStatus"]=="source_linked_listing_reference"
            and security["baselineMember"] is evidence["baselineMember"] is False
            and security["listingSource"]==evidence["listingSource"]==filing
            and security["id"]==evidence["id"]==issuer["id"]==grid
            and issuer["listingIds"]==[grid] and issuer["mic"]=="XNYS" and issuer["kind"]=="listed"
            and issuer["isin"]==security["isin"]=="US36828A1016"
            and doc["taxonomy"]=="us-gaap" and doc["lastSuccess"]==meta["lastSuccess"]
            and len(doc["records"])==meta["records"]
            and fact["tag"]=="Assets" and fact["unit"]=="USD" and fact.get("start") is None
            and fact["accession"]==accession and fact["form"]=="10-K" and fact["end"]=="2025-12-31"
            and fact["filed"]=="2026-01-29" and fact["sourceUrl"]==folder+accession+"-index.htm")
    except (ValueError,OSError,KeyError,TypeError,AttributeError):
        return False


def build(root=ROOT,now=None,fetch=get,pause=time.sleep,agent=None):
    now=now or datetime.now(timezone.utc);out=root/"data/sec-companyfacts";out.mkdir(parents=True,exist_ok=True)
    def read(p,default):
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default
    def write(p,data):
        tmp=p.with_suffix(".tmp");tmp.write_text(json.dumps(data,ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf-8");tmp.replace(p)
    idx=out/"index.json";prior=read(idx,{})
    if str(prior.get("lastAttempt",""))[:10]==now.date().isoformat():
        reconciled=with_grid_identity(root,prior)
        if reconciled!=prior:
            write(idx,reconciled)
        return reconciled
    seeds=load_seeds(root)
    ids={}
    for seed in seeds:
        if CIK.fullmatch(str(seed.get("cik",""))) and seed.get("mic") in EXCHANGES and seed.get("identityStatus")=="sec_ticker_exchange_association":
            ids.setdefault(seed["cik"],[]).append(seed["id"])
    agent=(agent if agent is not None else os.environ.get("STOCKWATCH_SEC_USER_AGENT","")).strip()
    allowed="@" in agent;stopped=False;status={}
    for cik,listings in list(ids.items())[:57]:
        dest=out/(cik+".json");old=read(dest,{});records=old.get("records",{})
        last=old.get("lastSuccess")
        state="awaiting_contact" if not allowed else "deferred" if stopped else "error"
        if allowed and not stopped:
            try:
                new=parse(cik,fetch(cik,agent),now.date())
                if not new:raise ValueError("no_selected_facts")
                if any(k in records and records[k]!=v for k,v in new.items()):raise ValueError("prior_fact_conflict")
                records={**records,**new};last=iso(now)
                write(dest,{"cik":cik,"taxonomy":"us-gaap","lastSuccess":last,"records":records,"notice":"As-filed facts; multiple fiscal periods and filing revisions retained. Not normalized standalone quarterly results."})
                state="ok"
            except Exception as e:
                state="error:"+type(e).__name__
                if isinstance(e,HTTPError) and e.code in (403,429):stopped=True
            pause(.4)
        status[cik]={"listingIds":listings,"status":state,"lastSuccess":last,"records":len(records),"path":"data/sec-companyfacts/"+cik+".json" if records else None}
    result={"schemaVersion":1,"lastAttempt":iso(now),"sourceUrl":DOCS,"issuers":status,"notice":"Selected issuer-level US-GAAP facts in reported units; no inferred quarters, values or price data. Initial six-year lookback; prior records preserved."}
    result=with_grid_identity(root,result)
    write(idx,result)
    print("SEC_COMPANYFACTS "+json.dumps({"issuers":len(status),"successful":sum(x["status"]=="ok" for x in status.values()),"retainedFacts":sum(x["records"] for x in status.values())}))
    return result
if __name__=="__main__":build()
