"""CF01x: quantify actual gap cells and recheck existing ECB source without publishing."""
import argparse,csv,io,json,re,sys
from collections import Counter
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.parse import urlparse
from statistical_archive_n85 import verify
from housing_mortgage_h113 import URL,AREAS,review
ROOT=Path(__file__).resolve().parents[1]
def quarter(p):
    if not re.fullmatch(r"20\d\dQ[1-4]",p):raise ValueError("quarter")
    return int(p[:4])*4+int(p[-1])-1
def month(p):
    if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])",p):raise ValueError("month")
    return int(p[:4])*12+int(p[-2:])-1
def grid(groups,parse,first,last):
    totals=Counter(records=0,internal=0,leading=0,trailing=0,series=0)
    detail=[]
    for key,rows in groups:
        periods={parse(r[0]) for r in rows}
        if len(periods)!=len(rows) or not periods or min(periods)<first or max(periods)>last:raise ValueError("series grid")
        values={"records":len(periods),"internal":max(periods)-min(periods)+1-len(periods),"leading":min(periods)-first,"trailing":last-max(periods),"series":1}
        totals.update(values);detail.append((key,values))
    if not detail:raise ValueError("empty grid")
    expected=totals["series"]*(last-first+1)
    if sum(totals[k] for k in ("records","internal","leading","trailing"))!=expected:raise ValueError("grid balance")
    return {**totals,"expectedCells":expected,"missingCells":expected-totals["records"]},detail
def load(root=ROOT):
    dk=json.loads((root/"data/housing-history-h109.json").read_bytes())
    ec=json.loads((root/"data/housing-mortgage-h113.json").read_bytes())
    verify("housing-history-h109.json",dk);verify("housing-mortgage-h113.json",ec)
    return dk,ec
def audit(dk,ec):
    groups=[(key,rows) for key,rows in dk["groups"] if key[0]=="DK"]
    geos={k[1] for k,_ in groups};segments={k[4] for k,_ in groups};metrics={k[5] for k,_ in groups}
    identities={(k[1],k[4],k[5]) for k,_ in groups}
    if (len(geos),len(segments),len(metrics),len(identities),len(groups))!=(15,3,3,135,135):raise ValueError("DK grid scope")
    d,detail=grid(groups,quarter,quarter("2015Q1"),quarter("2026Q2"))
    if set(k for k,_ in ec["groups"])!=set(AREAS):raise ValueError("ECB area scope")
    e,edetail=grid(ec["groups"],month,month("2010-01"),month("2026-10"))
    if type(ec["missingCells"]) is not int or not 0<=ec["missingCells"]<=e["missingCells"]:raise ValueError("ECB original missing count")
    return {"scope":"repository_gap_audit","denmark":{**d,"internalBySegment":dict(Counter({seg:sum(v["internal"] for k,v in detail if k[4]==seg) for seg in segments})),"sourceMissingCountFromPinnedNote":921,"sourceCellLevelVerified":False},
            "ecb":{**e,"internalByArea":{k:v["internal"] for k,v in edetail if v["internal"]},"originalSourceBlankRows":ec["missingCells"],"unexplainedGridDifference":e["missingCells"]-ec["missingCells"]},
            "publicPublication":False}
def ecb_recheck(ec,raw):
    validated=review(raw)
    seen={}
    for row in csv.DictReader(io.StringIO(raw.decode("utf-8-sig")),strict=True):
        p=row["TIME_PERIOD"]
        if "2010-01"<=p<="2026-10":
            seen[(row["REF_AREA"],p)]=bool(row["OBS_VALUE"])
    missing=Counter();counts=Counter()
    for area,rows in ec["groups"]:
        previous={r[0] for r in rows}
        for i in range(month("2010-01"),month("2026-10")+1):
            p=f"{i//12:04d}-{i%12+1:02d}"
            if p in previous:continue
            val=seen.get((area,p))
            status="numeric_now_available" if val is True else "source_row_blank" if val is False else "source_row_absent"
            counts[status]+=1
            if val is True:missing[area]+=1
    return {"scope":"existing_ecb_source_review","sourceSha256":validated["sourceSha256"],"reviewedMissingSnapshotCells":sum(counts.values()),
            "numericNowAvailable":counts["numeric_now_available"],"sourceRowBlank":counts["source_row_blank"],"sourceRowAbsent":counts["source_row_absent"],
            "recoverableByArea":dict(sorted(missing.items())),"publicPublication":False,"archiveWritten":False}
def fetch():
    with urlopen(Request(URL,headers={"User-Agent":"Nordl public statistics research","Accept":"text/csv"}),timeout=90) as r:
        if r.status!=200 or urlparse(r.geturl()).hostname!="data-api.ecb.europa.eu":raise ValueError("source response")
        raw=r.read(8*1024*1024+1)
    if not 0<len(raw)<=8*1024*1024:raise ValueError("source bound")
    return raw
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recheck-ecb",action="store_true")
    args=parser.parse_args()
    dk,ec=load()
    print("CF01_GAP_AUDIT "+json.dumps(audit(dk,ec),sort_keys=True),flush=True)
    if args.recheck_ecb:print("CF01_ECB_RECHECK "+json.dumps(ecb_recheck(ec,fetch()),sort_keys=True),flush=True)
if __name__=="__main__":
    try:main()
    except Exception as exc:
        print("CF01_GAP_REVIEW_FAILED "+type(exc).__name__,flush=True)
        sys.exit(1)
