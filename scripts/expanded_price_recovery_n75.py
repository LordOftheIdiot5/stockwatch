"""N75: reconcile the actual expanded-universe missing listing queue.
Read the public coverage metadata only; never request or persist quote rows.
"""
import argparse,json,re
from collections import Counter
from datetime import datetime,timezone
from pathlib import Path
from urllib.request import Request,urlopen
from live_coverage_readback_n51 import Audit,URL
ROOT=Path(__file__).resolve().parents[1]
EXPANDED=URL+"-expanded"
MAPPED="ISIN mapping available"
UNMAPPED="Exact ISIN mapping needed"
SOURCES={"Nasdaq","Euronext","Aquis","Cboe"}
OPTIONAL_SOURCES={"LSEG","TRADEcho","Marketstack"}
def reviewed_mics(path=None):
    """Reviewed exchange overlay (N59c): listing id -> actual market MIC, as the display Worker applies it."""
    doc=json.loads(Path(path or ROOT/"data/oslo-source-identities-n59c.json").read_text(encoding="utf-8"))
    if doc.get("schemaVersion")!=1 or not isinstance(doc.get("records"),list):raise ValueError("Oslo identity schema")
    return {r["listingId"]:r["mic"] for r in doc["records"] if r.get("mic") in ("XOSL","MERK","XOAS")}
def count(s):
    if not re.fullmatch(r"[0-9]+",s):raise ValueError("invalid count")
    return int(s)
def parse(body,base,expansion,reviewed=None):
    reviewed=reviewed_mics() if reviewed is None else reviewed
    if base.get("schemaVersion")!=1 or expansion.get("schemaVersion")!=1 or expansion["baselineCount"]!=len(base["records"]):raise ValueError("inventory contract")
    inventory={r["id"]:("original",r) for r in base["records"]}
    if len(inventory)!=len(base["records"]):raise ValueError("duplicate baseline")
    for r in expansion["records"]:
        if r["id"] in inventory or r["baselineMember"] is not False:raise ValueError("duplicate or invalid expansion")
        inventory[r["id"]]=("expansion",r)
    p=Audit();p.feed(body);p.close()
    if not p.total or len(p.tables)!=3:raise ValueError("coverage page contract")
    covered,universe,added,baseline=p.total
    if universe!=len(inventory) or covered!=baseline+added or not 0<=baseline<=covered<=universe:raise ValueError("coverage count")
    if p.tables[0][0]!=["Market","Listings","Covered","Remaining","ISIN mapping available","Mapping needed"] or p.tables[1][0]!=["Source","Eligible listings","Additional to baseline","Exclusive"] or p.tables[2][0]!=["Listing","Primary MIC","Inventory ID","Next identity step"]:raise ValueError("table schema")
    venues={}
    for row in p.tables[0][1:]:
        if len(row)!=6 or row[0] in venues:raise ValueError("venue row")
        mic=row[0];total,n,missing,mapped,unmapped=map(count,row[1:])
        if total!=n+missing or missing!=mapped+unmapped:raise ValueError("venue arithmetic")
        venues[mic]={"mic":mic,"listings":total,"covered":n,"remaining":missing,"mapped":mapped,"unmapped":unmapped}
    if sum(x["listings"] for x in venues.values())!=universe or sum(x["covered"] for x in venues.values())!=covered:raise ValueError("venue totals")
    src={}
    for row in p.tables[1][1:]:
        if len(row)!=4 or row[0] in src or row[0] not in SOURCES|OPTIONAL_SOURCES:raise ValueError("source row")
        n,a,e=map(count,row[1:])
        if not 0<=e<=a<=n<=universe or a>added:raise ValueError("source count")
        src[row[0]]={"source":row[0],"observations":n,"additionalToBaseline":a,"exclusive":e}
    if not SOURCES<=set(src)<=SOURCES|OPTIONAL_SOURCES or sum(x["exclusive"] for x in src.values())>added or sum(x["additionalToBaseline"] for x in src.values())<added:raise ValueError("source totals")
    missing={};groups=Counter()
    for row in p.tables[2][1:]:
        if len(row)!=4:raise ValueError("missing row")
        name,mic,ident,state=row
        if ident not in inventory or ident in missing or mic not in venues or state not in (MAPPED,UNMAPPED):raise ValueError("missing identity")
        cohort,ref=inventory[ident]
        if ref.get("mic") and ref["mic"]!=mic and reviewed.get(ident)!=mic:raise ValueError("MIC changed")
        if cohort=="expansion" and ref["name"]!=name:raise ValueError("expanded name changed")
        mapped=state==MAPPED
        missing[ident]={"id":ident,"name":name,"mic":mic,"cohort":cohort,"identityMappingAvailable":mapped,"next":"review_permitted_source_and_observation" if mapped else "review_exact_listing_identity"}
        groups[(mic,mapped)]+=1
    if len(missing)!=universe-covered:raise ValueError("missing count")
    for mic,v in venues.items():
        if groups[(mic,True)]!=v["mapped"] or groups[(mic,False)]!=v["unmapped"]:raise ValueError("missing venue reconciliation")
    by_cohort={}
    for cohort,total in (("original",len(base["records"])),("expansion",len(expansion["records"]))):
        m=sum(x["cohort"]==cohort for x in missing.values());by_cohort[cohort]={"listings":total,"covered":total-m,"remaining":m}
    stamp=[x for x in p.parts if x] # Existing parser records no quote values.
    return {"schemaVersion":1,"scope":"expanded_current_only_coverage_metadata","universe":universe,"covered":covered,"baseline":baseline,"additional":added,"remaining":len(missing),"byCohort":by_cohort,"byVenue":sorted(venues.values(),key=lambda x:(-x["remaining"],x["mic"])),"sources":list(src.values()),"missing":sorted(missing.values(),key=lambda x:(not x["identityMappingAvailable"],-venues[x["mic"]]["remaining"],x["mic"],x["id"])),"notice":"Coverage metadata, not saved price history or completed-session freshness. Mapping availability does not establish a licensed source or a tradable listing. No quote values captured."}
def main():
    parser=argparse.ArgumentParser();parser.add_argument("--out",required=True,type=Path);args=parser.parse_args()
    base=json.loads((ROOT/"data/listing-coverage-v1.json").read_text());expansion=json.loads((ROOT/"data/grid-listing-expansion-v1.json").read_text())
    with urlopen(Request(EXPANDED,headers={"User-Agent":"Nordl expanded coverage verifier","Cache-Control":"no-cache"}),timeout=20) as r:
        if r.status!=200 or r.geturl()!=EXPANDED:raise ValueError("coverage HTTP response")
        raw=r.read(1024*1024+1)
    if len(raw)>1024*1024:raise ValueError("coverage size")
    report=parse(raw.decode(),base,expansion)
    report["observedAt"]=datetime.now(timezone.utc).isoformat()
    args.out.parent.mkdir(parents=True,exist_ok=True);args.out.write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n")
    print("N75_EXPANDED_PRICE_QUEUE "+json.dumps({k:v for k,v in report.items() if k!="missing"}),flush=True)
if __name__=="__main__":main()
