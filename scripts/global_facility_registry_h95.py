"""Lossless review registry for international mineral facilities, not a current-status assessment."""
import csv,io,json,hashlib,sqlite3
from pathlib import Path
from collections import Counter,defaultdict
from decimal import Decimal,InvalidOperation
SOURCE="2024MYBv3_Facilities_table.csv"
SHA="2d6848d75544feca715843a47a031f593bd3310c1cff865deb967486b901f10b"
META_SHA="734ba58ac0450991553b1b9b942823009b7f22247c9dcf89e39461b6a130b46e"
BASE=["Global Entry","USGS Facility ID","Facility Name","Feature Type","Country (Short Form) or Locality","Level 2 (Commodity)","Annual Production Capacity","Capacity Unit","Capacity Code","Shared Capacity","Facility Status","Major Operating Company","Currentness Date","Data Source 1"]
def decimal_review(s):
    try:v=Decimal(s)
    except InvalidOperation:return None
    return str(v) if v.is_finite() and v>=0 else None
def review(raw):
    try:s=raw.decode("utf-8-sig")
    except UnicodeDecodeError:s=raw.decode("cp1252")
    reader=csv.DictReader(io.StringIO(s),strict=True)
    required=BASE+[k for i in range(1,9) for k in (f"Equity Owner {i}",f"Share of Equity Owner {i}")]
    if not set(required)<=set(reader.fieldnames or []) or len(set(reader.fieldnames))!=len(reader.fieldnames):raise ValueError("schema")
    facilities=defaultdict(list);entries=set();rows=[];owners=Counter();status=Counter();types=Counter();codes=Counter();shared=defaultdict(list);shares=Counter()
    for row in reader:
        if len(rows)>=30000 or None in row or any(v is None for v in row.values()):raise ValueError("row bounds")
        ident=row["USGS Facility ID"].strip();entry=row["Global Entry"].strip()
        if not ident or not entry or entry in entries:raise ValueError("identity")
        entries.add(entry);facilities[ident].append(row);rows.append(row)
        status[row["Facility Status"]]+=1;types[row["Feature Type"]]+=1;codes[row["Capacity Code"]]+=1
        if row["Shared Capacity"].strip():shared[row["Shared Capacity"]].append(entry)
        for i in range(1,9):
            name=row[f"Equity Owner {i}"].strip();share=row[f"Share of Equity Owner {i}"].strip()
            if name:owners[name]+=1;shares[share]+=1
    if not rows:raise ValueError("empty")
    conflicts=[]
    for ident,group in facilities.items():
        fields=[k for k in ("Facility Name","Country (Short Form) or Locality","Feature Type","Major Operating Company","Facility Status") if len({r[k] for r in group})>1]
        if fields:conflicts.append({"id":ident,"fields":fields})
    summary={"records":len(rows),"uniqueFacilityIds":len(facilities),"countryLabels":len({r["Country (Short Form) or Locality"] for r in rows}),"commodityLabels":len({r["Level 2 (Commodity)"] for r in rows}),"facilitiesWithOwnerName":sum(any(r[f"Equity Owner {i}"].strip() for r in a for i in range(1,9)) for a in facilities.values()),"facilitiesWithNonnegativeNumericCapacity":sum(any(decimal_review(r["Annual Production Capacity"]) is not None for r in a) for a in facilities.values()),"distinctOwnerStrings":len(owners),"sourceStatusCounts":dict(status),"featureTypeCounts":dict(types),"capacityCodeCounts":dict(codes),"repeatedSharedCapacityKeys":sum(len(a)>1 for a in shared.values()),"conflictingFacilityIdentityFields":len(conflicts),"ownershipShareSourceValues":dict(shares),"published":False}
    return rows,facilities,summary,conflicts
def main():
    directory=Path("h94-yearbook-raw-review");raw=(directory/SOURCE).read_bytes();meta=(directory/"2024_MYBv3_metadata.xml").read_bytes()
    if hashlib.sha256(raw).hexdigest()!=SHA or hashlib.sha256(meta).hexdigest()!=META_SHA:raise ValueError("source vintage")
    rows,facilities,summary,conflicts=review(raw)
    if len(rows)!=14752:raise ValueError("source record count")
    db=sqlite3.connect("h95-global-facilities.sqlite")
    with db:
        db.execute("CREATE TABLE source(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
        db.executemany("INSERT INTO source VALUES(?,?)",[("release","USGS 2024 International Minerals Yearbook"),("doi","10.5066/P1KEQASH"),("license","CC0-1.0"),("csv_sha256",SHA),("metadata_sha256",META_SHA)])
        db.execute("CREATE TABLE facility(id TEXT PRIMARY KEY,records INTEGER NOT NULL)")
        db.executemany("INSERT INTO facility VALUES(?,?)",[(k,len(v)) for k,v in facilities.items()])
        db.execute("CREATE TABLE source_record(entry TEXT PRIMARY KEY,facility_id TEXT NOT NULL REFERENCES facility(id),country TEXT,commodity TEXT,feature_type TEXT,operator TEXT,status TEXT,capacity_raw TEXT,capacity_unit TEXT,shared_capacity TEXT,source_json TEXT NOT NULL)")
        db.executemany("INSERT INTO source_record VALUES(?,?,?,?,?,?,?,?,?,?,?)",[(r["Global Entry"].strip(),r["USGS Facility ID"].strip(),r["Country (Short Form) or Locality"],r["Level 2 (Commodity)"],r["Feature Type"],r["Major Operating Company"],r["Facility Status"],r["Annual Production Capacity"],r["Capacity Unit"],r["Shared Capacity"],json.dumps(r,ensure_ascii=True)) for r in rows])
        db.execute("CREATE TABLE owner_evidence(entry TEXT REFERENCES source_record(entry),slot INTEGER,owner_raw TEXT,share_raw TEXT,PRIMARY KEY(entry,slot))")
        db.executemany("INSERT INTO owner_evidence VALUES(?,?,?,?)",[(r["Global Entry"].strip(),i,r[f"Equity Owner {i}"],r[f"Share of Equity Owner {i}"]) for r in rows for i in range(1,9) if r[f"Equity Owner {i}"].strip()])
        for name,field in [("commodity","commodity"),("facility","facility_id"),("country","country"),("operator","operator")]:db.execute(f"CREATE INDEX record_{name} ON source_record({field})")
        db.execute("CREATE INDEX owner_name ON owner_evidence(owner_raw)")
        if db.execute("PRAGMA integrity_check").fetchone()[0]!="ok" or db.execute("PRAGMA foreign_key_check").fetchall() or [json.loads(x[0]) for x in db.execute("SELECT source_json FROM source_record ORDER BY rowid")]!=rows:raise ValueError("database integrity or roundtrip")
        summary["ownerEvidenceRows"]=db.execute("SELECT count(*) FROM owner_evidence").fetchone()[0]
    db.close()
    summary.update({"sourceSha256":SHA,"metadataSha256":META_SHA,"integrity":True,"note":"Raw source strings; nonnegative numeric capacity is syntax coverage only, not confirmed usable capacity. Ownership and status are source assertions, not independently verified current facts. No sum of shared capacity."})
    Path("h95-global-facility-review.json").write_text(json.dumps({"summary":summary,"identityConflicts":conflicts},indent=2,ensure_ascii=True)+"\n")
    print("H95_FACILITY_REGISTRY "+json.dumps(summary,ensure_ascii=True),flush=True)
if __name__=="__main__":main()
