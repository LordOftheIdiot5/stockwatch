"""Normalize the official public USGS workbook into a source-preserving research DB.
Aggregate regional facility counts only for atlas preview; no guessed coordinates or capacity sums.
"""
import argparse,hashlib,io,json,sqlite3
from pathlib import Path
from collections import Counter,defaultdict
from datetime import datetime,timezone,date
from openpyxl import load_workbook
from mining_facilities_review_n78 import CAT,MAX,catalog,get,review
SHEET="US facility database_reconciled"
SOURCE="https://www.usgs.gov/data/mines-smelters-refineries-and-recycling-facilities-united-states"
REQUIRED=["USGS Facility ID","Facility Name","Feature Type","Level 2 (Commodity)","Facility Status","First-Level Administrative Division name","Major Operating Company","Annual Production Capacity","Capacity Unit","Equity Owner 1","Share of Equity Owner 1","Data Source 1"]
def string(v):
    if v is None:return ""
    if isinstance(v,(datetime,date)):return v.isoformat()
    return str(v).strip()
def normalize(raw,out):
    if Path(out).exists():raise ValueError("output exists")
    book=load_workbook(io.BytesIO(raw),read_only=True,data_only=True,keep_links=False)
    db=sqlite3.connect(out)
    try:
        sheet=book[SHEET];it=sheet.iter_rows(values_only=True)
        headers=[string(v) for v in next(it)]
        indexes={n:i for i,n in enumerate(headers) if n}
        if len(indexes)!=sum(bool(x) for x in headers) or not set(REQUIRED)<=indexes.keys():raise ValueError("source schema")
        db.execute("CREATE TABLE source_rows(row_number INTEGER PRIMARY KEY,facility_id TEXT NOT NULL,name TEXT NOT NULL,feature_type TEXT,commodity TEXT,status TEXT,region TEXT,raw_fields_json TEXT NOT NULL)")
        db.execute("CREATE TABLE provenance(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
        regions=defaultdict(set);assets=defaultdict(set);types=defaultdict(set);commodities=defaultdict(set);statuses=defaultdict(set)
        count=0;owner_rows=0;capacity_rows=0
        for line,row in enumerate(it,2):
            if line>100000 or len(row)!=len(headers):raise ValueError("row bounds")
            if not any(string(v) for v in row):continue
            fields={k:string(row[i]) for k,i in indexes.items()}
            ident=fields["USGS Facility ID"];name=fields["Facility Name"];typ=fields["Feature Type"];com=fields["Level 2 (Commodity)"];status=fields["Facility Status"];region=fields["First-Level Administrative Division name"]
            if not ident or not name or not com or not region:raise ValueError("identity fields")
            count+=1;assets[ident].add(name);regions[region].add(ident);types[typ].add(ident);commodities[com].add(ident);statuses[status].add(ident)
            owner_rows+=bool(fields["Equity Owner 1"]);capacity_rows+=bool(fields["Annual Production Capacity"])
            db.execute("INSERT INTO source_rows VALUES (?,?,?,?,?,?,?,?)",(line,ident,name,typ,com,status,region,json.dumps(fields,ensure_ascii=False,sort_keys=True)))
        if not count:raise ValueError("empty")
        db.execute("CREATE INDEX facility_lookup ON source_rows(facility_id,commodity,region)")
        db.executemany("INSERT INTO provenance VALUES (?,?)",[("source",SOURCE),("doi","10.5066/P1BUPUAM"),("license","CC0-1.0"),("sha256",hashlib.sha256(raw).hexdigest()),("retrieved_at",datetime.now(timezone.utc).isoformat())])
        db.commit()
        total,unique=db.execute("SELECT COUNT(*),COUNT(DISTINCT facility_id) FROM source_rows").fetchone()
        if total!=count or unique!=len(assets) or db.execute("PRAGMA integrity_check").fetchone()[0]!="ok":raise ValueError("reconcile")
        def counts(groups):return {k:len(v) for k,v in sorted(groups.items())}
        return {"source":SOURCE,"license":"CC0-1.0","sha256":hashlib.sha256(raw).hexdigest(),"sourceRows":total,"uniqueFacilityIds":unique,"nameVariants":sum(len(v)>1 for v in assets.values()),"regionLabels":len(regions),"commodityLabels":len(commodities),"rowsWithOwner1":owner_rows,"rowsWithCapacityField":capacity_rows,"regionFacilityIds":counts(regions),"commodityFacilityIds":counts(commodities),"typeFacilityIds":counts(types),"statusFacilityIds":counts(statuses),"warning":"Distinct IDs within each category; overlapping categories are not additive. Capacity fields may contain symbols or nonnumeric values. No operating status or ownership inferred.","sqliteIntegrity":True,"published":False}
    finally:db.close();book.close()
def main():
    a=argparse.ArgumentParser();a.add_argument("--out",required=True);a.add_argument("--receipt",required=True);args=a.parse_args()
    files=catalog(json.loads(get(CAT,4*1024*1024)))
    candidates=[(n,u) for n,u in files if n.endswith("_worksheet.xlsx")]
    if len(candidates)!=1:raise ValueError("workbook identity")
    name,url=candidates[0];raw=get(url,MAX);review(name,raw)
    d=normalize(raw,args.out)
    Path(args.receipt).write_text(json.dumps(d,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("N78_FACILITY_NORMALIZED "+json.dumps(d,ensure_ascii=True),flush=True)
if __name__=="__main__":main()
