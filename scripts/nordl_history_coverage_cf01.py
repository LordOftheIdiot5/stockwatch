"""Discover verified statistical snapshot history without copying source values.
Repository evidence only, not a live database or a grant of reuse rights.
"""
import argparse,json,re
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from statistical_archive_n85 import HOUSING,LONG_HOUSING,MORTGAGE,verify

ROOT=Path(__file__).resolve().parents[1]
FILES=tuple(HOUSING)+tuple(LONG_HOUSING)+tuple(MORTGAGE)+("materials-n77.json",)
def period(value):
    if not isinstance(value,str):raise ValueError("period type")
    m=re.fullmatch(r"(19\d\d|20\d\d)(?:(Q)([1-4])|(?:M|-)(0[1-9]|1[0-2]))?",value)
    if not m:raise ValueError("period format")
    year=int(m[1])
    if m[2]:return "quarterly",year*4+int(m[3])-1,f"{year}Q{m[3]}"
    if m[4]:return "monthly",year*12+int(m[4])-1,f"{year}-{m[4]}"
    return "annual",year,str(year)
def observations(filename,doc):
    if filename=="materials-n77.json":
        # Mixed production/reserve/statistical values are not price histories.
        for r in doc["rows"]:
            if len(r)!=12:raise ValueError("materials schema")
            if re.fullmatch(r"(19\d\d|20\d\d)",str(r[7])):
                yield "USGS",tuple(r[:7]),str(r[7]),r[3],"materials_statistics"
        return
    if filename in MORTGAGE:
        source="ECB" if filename=="housing-mortgage-h113.json" else "SSB"
        for key,rows in doc["groups"]:
            ident=(key,) if isinstance(key,str) else tuple(key)
            for stamp,_,_ in rows:
                yield source,ident,stamp,key if isinstance(key,str) else "NO","mortgage_rates"
        return
    if "groups" in doc:
        for key,rows in doc["groups"]:
            for stamp,_ in rows:yield key[0],tuple(key),stamp,key[1],"housing"
    else:
        for r in doc["rows"]:yield r[0],tuple(r[:2]+r[4:5]+r[6:7]),r[5],r[1],"housing"
def summarize(filename,doc,digest):
    verified=verify(filename,doc)
    groups=defaultdict(lambda:{"series":defaultdict(set),"geographies":set(),"periods":{},"rows":0,"kind":None})
    for source,key,raw,geo,kind in observations(filename,doc):
        frequency,index,label=period(raw)
        g=groups[(source,frequency)]
        g["rows"]+=1
        g["kind"]=kind
        g["geographies"].add(geo)
        g["periods"][index]=label
        g["series"][key].add(index)
    emitted=sum(g["rows"] for g in groups.values())
    if filename!="materials-n77.json" and emitted!=verified:raise ValueError("coverage count")
    if emitted>verified:raise ValueError("coverage count")
    results=[]
    for (source,frequency),g in sorted(groups.items()):
        periods=g["periods"];series=g["series"];first,last=min(periods),max(periods)
        gaps=sum(max(v)-min(v)+1-len(v) for v in series.values())
        # Mixed-source ranges are never merged, and series outside their own observed
        # endpoints are not treated as missing. Duplicate rows remain visible as counts.
        results.append({"dataset":filename.removesuffix(".json"),"sourceCode":source,"kind":g["kind"],"frequency":frequency,
            "firstPeriod":periods[first],"lastPeriod":periods[last],"distinctPeriods":len(periods),
            "records":g["rows"],"series":len(series),"geographyCodes":len(g["geographies"]),
            "internalMissingSeriesPeriods":gaps,"distinctSeriesPeriods":sum(len(v) for v in series.values()),
            "snapshotVerifiedRecords":verified,"snapshotRowsWithoutSupportedPeriod":verified-emitted,
            "snapshotSha256":digest,"retrievedAt":doc.get("retrievedAt"),"evidenceType":"validated_repository_snapshot",
            "liveArchiveReadbackVerified":False,"publicPublication":False})
    return results
def discover(root=ROOT,kind=None):
    import hashlib
    out=[]
    for filename in FILES:
        raw=(root/"data"/filename).read_bytes()
        if not 0<len(raw)<=8*1024*1024:raise ValueError("snapshot size")
        rows=summarize(filename,json.loads(raw),hashlib.sha256(raw).hexdigest())
        out.extend(r for r in rows if kind is None or r["kind"]==kind)
    return out
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kind",choices=["housing","mortgage_rates","materials_statistics"])
    args=parser.parse_args()
    rows=discover(kind=args.kind)
    print("CF01_HISTORY_COVERAGE "+json.dumps({"scope":"internal_discovery_only","publicPublication":False,"datasets":rows,"notice":"Observed periods, not guaranteed continuous coverage, source values or live storage verification. Counts overlap across snapshots."},separators=(",",":"),sort_keys=True))
if __name__=="__main__":main()
