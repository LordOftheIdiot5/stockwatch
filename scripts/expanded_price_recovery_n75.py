"""N75: reconcile the actual expanded-universe missing listing queue.
Read the public coverage metadata only; never request or persist quote rows.
"""
import argparse,json,re
from collections import Counter
from datetime import date,datetime,timezone,timedelta
from pathlib import Path
from urllib.request import Request,urlopen
from live_coverage_readback_n51 import Audit,URL
from market_source_health_n56d import read_nasdaq
ROOT=Path(__file__).resolve().parents[1]
EXPANDED=URL+"-expanded"
SUMMARY=URL+"-summary-v2"
ORIGIN="https://stocks.nordl.dev"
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
def parse(body,base,expansion,reviewed=None,*,as_of=None):
    reviewed=reviewed_mics() if reviewed is None else reviewed
    as_of=as_of if as_of is not None else datetime.now(timezone.utc).date()
    if type(as_of) is not date:raise ValueError("coverage date")
    if base.get("schemaVersion")!=1 or expansion.get("schemaVersion")!=1 or expansion["baselineCount"]!=len(base["records"]):raise ValueError("inventory contract")
    inventory={r["id"]:("original",r) for r in base["records"]}
    if len(inventory)!=len(base["records"]):raise ValueError("duplicate baseline")
    for r in expansion["records"]:
        if r["id"] in inventory or r["baselineMember"] is not False:raise ValueError("duplicate or invalid expansion")
        inventory[r["id"]]=("expansion",r)
    p=Audit();p.feed(body);p.close()
    if not p.total or len(p.tables)!=3 or not all(p.tables):raise ValueError("coverage page contract")
    covered,universe,added,baseline=p.total
    if universe!=len(inventory) or covered!=baseline+added or not 0<=baseline<=covered<=universe:raise ValueError("coverage count")
    # Match the display Worker: original valid dated IDs at or before UTC day;
    # reference-only expansion contributes no baseline. Reviewed Oslo MIC overrides original MIC.
    def eligible_date(value):
        if not isinstance(value,str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",value):return False
        try:return date.fromisoformat(value)<=as_of
        except ValueError:return False
    baseline_ids={ident for ident,(cohort,ref) in inventory.items() if cohort=="original" and eligible_date(ref.get("priceDate"))}
    if len(baseline_ids)!=baseline:raise ValueError("baseline identity count")
    effective={ident:(reviewed.get(ident,ref.get("mic")) if cohort=="original" else ref.get("mic")) or "Unknown" for ident,(cohort,ref) in inventory.items()}
    if p.tables[0][0]!=["Market","Listings","Covered","Remaining","ISIN mapping available","Mapping needed"] or p.tables[1][0]!=["Source","Eligible listings","Additional to baseline","Exclusive"] or p.tables[2][0]!=["Listing","Primary MIC","Inventory ID","Next identity step"]:raise ValueError("table schema")
    venues={}
    for row in p.tables[0][1:]:
        if len(row)!=6 or row[0] in venues:raise ValueError("venue row")
        mic=row[0];total,n,missing,mapped,unmapped=map(count,row[1:])
        if total!=n+missing or missing!=mapped+unmapped:raise ValueError("venue arithmetic")
        venues[mic]={"mic":mic,"listings":total,"covered":n,"remaining":missing,"mapped":mapped,"unmapped":unmapped}
    if sum(x["listings"] for x in venues.values())!=universe or sum(x["covered"] for x in venues.values())!=covered:raise ValueError("venue totals")
    if {mic:v["listings"] for mic,v in venues.items()}!=dict(Counter(effective.values())):raise ValueError("venue inventory mismatch")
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
        if effective[ident]!=mic:raise ValueError("MIC changed")
        if ident in baseline_ids:raise ValueError("dated baseline listing marked missing")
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
def reconcile_summary(summary,report,now):
    """Match the live v2 aggregate to the exact HTML recovery queue; no prices."""
    keys={"schemaVersion","cohort","universe","covered","baseline","additional","remaining","checkedAt","sourceCounts","original","expansion"}
    if not isinstance(summary,dict) or set(summary)!=keys or type(summary["schemaVersion"]) is not int or summary["schemaVersion"]!=2 or summary["cohort"]!="expanded-research":raise ValueError("expanded summary schema")
    for k in ("universe","covered","baseline","additional","remaining"):
        if type(summary[k]) is not int or summary[k]<0 or summary[k]>summary["universe"] or summary[k]!=report[k]:raise ValueError("expanded summary totals mismatch")
    if summary["covered"]!=summary["baseline"]+summary["additional"] or summary["covered"]+summary["remaining"]!=summary["universe"]:raise ValueError("expanded summary arithmetic")
    for name in ("original","expansion"):
        expected=report["byCohort"][name]
        supplied=summary[name]
        count_key="universe" if name=="original" else "listings"
        if not isinstance(supplied,dict) or set(supplied)!={count_key,"covered","remaining"}:raise ValueError("expanded summary cohort schema")
        for a,b in ((count_key,"listings"),("covered","covered"),("remaining","remaining")):
            if type(supplied[a]) is not int or supplied[a]!=expected[b]:raise ValueError("expanded summary cohort mismatch")
    stamp=summary["checkedAt"]
    try:
        if not isinstance(stamp,str):raise ValueError("timestamp")
        checked=datetime.fromisoformat(stamp.replace("Z","+00:00"))
        if checked.utcoffset()!=timedelta(0) or not now-timedelta(minutes=15)<=checked<=now+timedelta(minutes=2):raise ValueError("timestamp")
    except (TypeError,ValueError,OverflowError) as e:raise ValueError("expanded summary timestamp") from e
    expected={x["source"]:(x["observations"],x["exclusive"]) for x in report["sources"]}
    observed={}
    if not isinstance(summary["sourceCounts"],list):raise ValueError("expanded summary source schema")
    for row in summary["sourceCounts"]:
        if not isinstance(row,dict) or set(row)!={"source","observations","exclusive"} or not isinstance(row["source"],str) or row["source"] in observed:raise ValueError("expanded summary source schema")
        if not all(type(row[k]) is int and 0<=row[k]<=summary["universe"] for k in ("observations","exclusive")) or row["exclusive"]>row["observations"]:raise ValueError("expanded summary source count")
        observed[row["source"]]=(row["observations"],row["exclusive"])
    if observed!=expected:raise ValueError("expanded summary source mismatch")
    return {"schemaVersion":2,"endpoint":SUMMARY,"checkedAt":stamp,"exactQueueMatch":True}

def read_summary():
    with urlopen(Request(SUMMARY,headers={"Origin":ORIGIN,"User-Agent":"Nordl expanded coverage verifier","Cache-Control":"no-cache"}),timeout=15) as r:
        if r.status!=200 or r.geturl()!=SUMMARY or r.headers.get("Access-Control-Allow-Origin")!=ORIGIN or "no-store" not in r.headers.get("Cache-Control",""):raise ValueError("expanded summary HTTP/CORS contract")
        raw=r.read(16385)
    if len(raw)>16384:raise ValueError("expanded summary size")
    return json.loads(raw)

def recovery_actions(report,nasdaq,marketstack=None):
    """Classify actual coverage gaps; do not treat zero eligible rows as an outage proof."""
    by_source={x["source"]:x["observations"] for x in report["sources"]}
    actions=[]
    for source,n in by_source.items():
        state="eligible_observations_present" if n else "no_eligible_observations"
        next_step="verify_original_dates_and_retention" if n else "review_existing_source_receipt_and_eligibility"
        if source=="Nasdaq" and isinstance(nasdaq,dict):
            if nasdaq.get("state")=="Collector paused":
                state="collector_paused"
                next_step="read_private_pause_receipt_before_any_retry"
            elif nasdaq.get("state")=="Cloud refresh verified" and nasdaq.get("eligible",0)>0 and n:
                state="public_refresh_verified"
            elif not n:
                next_step="inspect_existing_collector_receipt"
        if source=="Marketstack" and not n and isinstance(marketstack,dict) and marketstack.get("status")=="awaiting_first_publication" and marketstack.get("rows")==[]:
            state="no_eligible_observations"
            next_step="verify_first_publication_and_existing_provider_key_entitlement"
        actions.append({"source":source,"eligible":n,"state":state,"next":next_step})
    groups=Counter()
    for row in report["missing"]:
        groups[(row["mic"],"mapped" if row["identityMappingAvailable"] else "unmapped")]+=1
    venues=[{"mic":v["mic"],"mapped":groups[(v["mic"],"mapped")],"unmapped":groups[(v["mic"],"unmapped")]} for v in report["byVenue"] if v["remaining"]]
    return {"sources":actions,"identityMappedMissing":sum(v["mapped"] for v in venues),"identityUnmappedMissing":sum(v["unmapped"] for v in venues),"byVenue":venues,"notice":"Recovery priorities only; no source access, retry or publication authorized by this report."}

def configured_recovery_routes(report,marketstack,tradecho,nasdaq):
    """Exact ID intersections with current missing queue, not provider entitlement.
    No price fields, credential use, acquisition or changes to the collectors.
    """
    def records(doc,label):
        if not isinstance(doc,dict) or doc.get("schemaVersion")!=1 or not isinstance(doc.get("records"),list):
            raise ValueError(label+" target schema")
        ids={}
        for r in doc["records"]:
            if not isinstance(r,dict) or not isinstance(r.get("listingId"),str) or not r["listingId"] or not isinstance(r.get("mic"),str) or r["listingId"] in ids:
                raise ValueError(label+" target identity")
            ids[r["listingId"]]=r["mic"]
        return ids
    ms=records(marketstack,"Marketstack")
    nd=records(nasdaq,"Nasdaq")
    if not isinstance(tradecho,dict) or tradecho.get("schemaVersion")!=1 or not isinstance(tradecho.get("listingIds"),list):
        raise ValueError("TRADEcho target schema")
    ids=tradecho["listingIds"]
    if any(not isinstance(i,str) or not i for i in ids) or len(set(ids))!=len(ids) or len(ids)>30:
        raise ValueError("TRADEcho target identity")
    tc=set(ids)
    counts=Counter()
    combinations=Counter()
    route_rows=[]
    missing=report["missing"]
    if len({r["id"] for r in missing})!=len(missing) or len(missing)!=report["remaining"]:
        raise ValueError("missing routing scope")
    for row in missing:
        ident,mic=row["id"],row["mic"]
        routes=[]
        if ms.get(ident)==mic:routes.append("Marketstack")
        if nd.get(ident)==mic:routes.append("Nasdaq_fixed")
        if ident in tc and nd.get(ident)==mic:routes.append("TRADEcho_stable")
        # A reviewed stable TRADEcho target may resolve via the private reference
        # rather than the public fixed mapping. Record its configured membership
        # separately, without making an exact public mapping claim.
        if ident in tc and "TRADEcho_stable" not in routes:routes.append("TRADEcho_stable_reference_review")
        for route in routes:counts[route]+=1
        combinations["+".join(routes) if routes else "no_configured_exact_target"]+=1
        route_rows.append({"id":ident,"mic":mic,"cohort":row["cohort"],"identityMappingAvailable":row["identityMappingAvailable"],"configuredRoutes":routes})
    return {"remaining":len(missing),"configuredTargetCounts":{"Marketstack":len(ms),"Nasdaq_fixed":len(nd),"TRADEcho_stable":len(tc)},
        "missingRouteCounts":dict(counts),"overlapGroups":dict(combinations),
        "missingWithConfiguredTarget":sum(bool(r["configuredRoutes"]) for r in route_rows),
        "missingWithoutConfiguredTarget":sum(not r["configuredRoutes"] for r in route_rows),
        "rows":route_rows,"notice":"Public configured target intersections only. Private reference mappings and other provider coverage are not enumerated; no access, acquisition, eligibility or net coverage claim."}

def main():
    parser=argparse.ArgumentParser();parser.add_argument("--out",required=True,type=Path);args=parser.parse_args()
    base=json.loads((ROOT/"data/listing-coverage-v1.json").read_text());expansion=json.loads((ROOT/"data/grid-listing-expansion-v1.json").read_text())
    with urlopen(Request(EXPANDED,headers={"User-Agent":"Nordl expanded coverage verifier","Cache-Control":"no-cache"}),timeout=20) as r:
        if r.status!=200 or r.geturl()!=EXPANDED:raise ValueError("coverage HTTP response")
        raw=r.read(1024*1024+1)
    if len(raw)>1024*1024:raise ValueError("coverage size")
    report=parse(raw.decode(),base,expansion)
    summary=read_summary()
    now=datetime.now(timezone.utc)
    report["summaryVerification"]=reconcile_summary(summary,report,now)
    report["observedAt"]=now.isoformat()
    try:
        report["nasdaqPublicHealth"]=read_nasdaq()
    except (OSError,ValueError,TypeError,KeyError):
        report["nasdaqPublicHealth"]={"state":"unavailable"}
    try:
        marketstack=json.loads((ROOT/"data/marketstack-closes-v1.json").read_text())
    except (OSError,ValueError):
        marketstack=None
    report["recoveryActions"]=recovery_actions(report,report["nasdaqPublicHealth"],marketstack)
    routes=configured_recovery_routes(report,
        json.loads((ROOT/"data/marketstack-targets-v1.json").read_text()),
        json.loads((ROOT/"deploy/nasdaq-current/lseg-nordic-targets.json").read_text()),
        json.loads((ROOT/"scripts/nasdaq_official_csv_targets.json").read_text()))
    report["configuredRecoveryRoutes"]=routes

    args.out.parent.mkdir(parents=True,exist_ok=True);args.out.write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n")
    print("N75_EXPANDED_PRICE_QUEUE "+json.dumps({k:v for k,v in report.items() if k not in {"missing","configuredRecoveryRoutes"}}),flush=True)
    print("CF01_CONFIGURED_RECOVERY_ROUTES "+json.dumps({k:v for k,v in routes.items() if k!="rows"}),flush=True)
if __name__=="__main__":main()
