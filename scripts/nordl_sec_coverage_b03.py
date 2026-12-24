"""Read-only annual financial field coverage from existing SEC snapshots.
This is availability metadata, not normalized statements, valuation, or a historical universe replay.
"""
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
import argparse, hashlib, json, math, re

ROOT = Path(__file__).resolve().parents[1]
FLOW = {"RevenueFromContractWithCustomerExcludingAssessedTax":"revenue",
        "Revenues":"revenue","SalesRevenueNet":"revenue","NetIncomeLoss":"income",
        "NetCashProvidedByUsedInOperatingActivities":"ocf",
        "PaymentsToAcquirePropertyPlantAndEquipment":"capex"}
STOCK = {"Assets":"assets","StockholdersEquity":"equity"}
FIELDS = frozenset(FLOW.values()) | frozenset(STOCK.values())
ANNUAL = {"10-K","10-K/A","20-F","20-F/A","40-F","40-F/A"}
CIK = re.compile(r"[0-9]{10}")
ACCESSION = re.compile(r"[0-9]{10}-[0-9]{2}-[0-9]{6}")
MAX_FILE = 8 * 1024 * 1024
MAX_ISSUERS = 1000
MAX_TOTAL = 128 * 1024 * 1024

def require(ok, message):
    if not ok:
        raise ValueError(message)

def day(v):
    require(isinstance(v,str), "date type")
    d = date.fromisoformat(v)
    require(d.isoformat()==v, "noncanonical date")
    return d

def load(path):
    with path.open("rb") as f:
        raw = f.read(MAX_FILE+1)
    require(0<len(raw)<=MAX_FILE, "snapshot size")
    return json.loads(raw), hashlib.sha256(raw).hexdigest(), len(raw)

def availability(cik, meta, doc, as_of):
    require(CIK.fullmatch(cik) and doc.get("cik")==cik and doc.get("taxonomy")=="us-gaap", "issuer identity")
    records=doc["records"]
    require(isinstance(records,dict) and type(meta["records"]) is int and len(records)==meta["records"] and len(records)>0,"index fact count")
    require(doc.get("lastSuccess")==meta.get("lastSuccess"),"snapshot timestamp mismatch")
    flows=defaultdict(lambda:defaultdict(list)); stocks=defaultdict(lambda:defaultdict(list))
    for k,f in records.items():
        tag=f["tag"];unit=f["unit"];acc=f["accession"];value=f["value"]
        end=day(f["end"]);filed=day(f["filed"]);start=day(f["start"]) if f.get("start") else None
        require(ACCESSION.fullmatch(acc) and end<=filed and (start is None or start<=end),"fact chronology or accession")
        require(k=="|".join((tag,unit,str(start or ""),str(end),acc)),"fact identity")
        require(f["sourceUrl"]==f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-','')}/{acc}-index.htm","fact source")
        require(type(value) in (int,float) and math.isfinite(value),"fact value")
        if f["form"] not in ANNUAL or filed>as_of or unit!="USD":
            continue
        if tag in FLOW and start and 350<=(end-start).days+1<=380:
            flows[(start,end)][FLOW[tag]].append(f)
        elif tag in STOCK and start is None:
            stocks[end][STOCK[tag]].append(f)
    periods=[]
    intervals=sorted(flows,key=lambda x:(x[1],x[0]))
    for start,end in intervals:
        present=[]; conflicts=[]; lineage={}
        for field,items in sorted({**flows[(start,end)],**stocks[end]}.items()):
            latest=max(f["filed"] for f in items)
            selected=[f for f in items if f["filed"]==latest]
            if len({f["value"] for f in selected})!=1:
                conflicts.append(field);continue
            present.append(field)
            lineage[field]={"filed":latest,"tags":sorted({f["tag"] for f in selected}),
                            "accessions":sorted({f["accession"] for f in selected})}
        overlap=any((a,b)!=(start,end) and a<=end and start<=b for a,b in intervals)
        periods.append({"start":str(start),"end":str(end),"present":present,
                        "missing":sorted(FIELDS-set(present)),"conflicts":conflicts,
                        "overlapsOtherInterval":overlap,"lineage":lineage})
    latest=periods[-1] if periods else None
    latest_ambiguous=bool(latest and latest["overlapsOtherInterval"])
    complete=sum(not p["missing"] for p in periods)
    unique_complete=sum(not p["missing"] and not p["overlapsOtherInterval"] for p in periods)
    return {"cik":cik,"listingIds":meta["listingIds"],"factCount":len(records),
            "sourceStatus":meta["status"],"lastSuccess":meta["lastSuccess"],
            "annualIntervals":len(periods),"sixFieldIntervals":complete,
            "nonOverlappingSixFieldIntervals":unique_complete,
            "latestEnd":latest["end"] if latest else None,
            "latestMissing":latest["missing"] if latest else sorted(FIELDS),
            "latestIntervalAmbiguous":latest_ambiguous,"periods":periods,
            "scopeVerified":False,"valuationReady":False}

def audit(root, as_of):
    base=root/"data/sec-companyfacts"
    idx,index_hash,total=load(base/"index.json")
    require(idx["schemaVersion"]==1 and isinstance(idx["issuers"],dict) and 0<len(idx["issuers"])<=MAX_ISSUERS,"index schema")
    require(day(idx["lastAttempt"][:10])<=as_of,"index newer than as-of")
    rows=[];unavailable=[];ids=set()
    for cik,m in sorted(idx["issuers"].items()):
        require(CIK.fullmatch(cik),"CIK")
        listings=m["listingIds"]
        require(isinstance(listings,list) and listings and all(isinstance(x,str) and x and len(x)<=128 for x in listings),"listing IDs")
        require(len(set(listings))==len(listings) and not ids.intersection(listings),"duplicate listing identity")
        ids.update(listings)
        require(type(m["records"]) is int and m["records"]>=0,"record count")
        if not m["records"]:
            require(m.get("path") is None,"empty snapshot path")
            unavailable.append({"cik":cik,"listingIds":listings,"sourceStatus":m["status"]})
            continue
        require(m["path"]==f"data/sec-companyfacts/{cik}.json","unexpected snapshot path")
        doc,digest,size=load(base/(cik+".json"));total+=size
        require(total<=MAX_TOTAL,"audit byte limit")
        row=availability(cik,m,doc,as_of);row["snapshotSha256"]=digest;rows.append(row)
    require(sum(x["factCount"] for x in rows)==sum(m["records"] for m in idx["issuers"].values()),"cohort total mismatch")
    missing=Counter(k for x in rows for k in x["latestMissing"])
    for _ in unavailable: missing.update(FIELDS)
    summary={"indexedIssuers":len(idx["issuers"]),"readIssuers":len(rows),"unavailableIssuers":len(unavailable),
             "facts":sum(x["factCount"] for x in rows),
             "annualIntervals":sum(x["annualIntervals"] for x in rows),
             "sixFieldIntervals":sum(x["sixFieldIntervals"] for x in rows),
             "nonOverlappingSixFieldIntervals":sum(x["nonOverlappingSixFieldIntervals"] for x in rows),
             "issuersAtLeastFiveAnnualIntervals":sum(x["annualIntervals"]>=5 for x in rows),
             "issuersAtLeastFiveSixFieldIntervals":sum(x["sixFieldIntervals"]>=5 for x in rows),
             "issuersAtLeastFiveNonOverlappingSixFieldIntervals":sum(x["nonOverlappingSixFieldIntervals"]>=5 for x in rows),
             "latestMissing":dict(sorted(missing.items())),
             "latestAmbiguousIssuers":sum(x["latestIntervalAmbiguous"] for x in rows)}
    return {"schemaVersion":1,"method":"B03-sec-annual-coverage-v1","asOf":str(as_of),
            "indexSha256":index_hash,"indexLastAttempt":idx["lastAttempt"],
            "scope":"repository_snapshot_coverage_only","historicalUniverseReplay":False,
            "normalizedStatements":False,"valuationReady":False,"publicPublication":False,
            "archiveWritten":False,"summary":summary,"issuers":rows,"unavailable":unavailable}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--as-of",required=True);p.add_argument("--out",type=Path)
    a=p.parse_args();as_of=day(a.as_of)
    require(as_of<=datetime.now(timezone.utc).date(),"future audit")
    report=audit(ROOT,as_of)
    if a.out:
        a.out.write_text(json.dumps(report,sort_keys=True,separators=(",",":"))+"\n",encoding="utf-8")
    print("B03_SEC_COVERAGE "+json.dumps(report["summary"],sort_keys=True))
if __name__=="__main__":
    main()
