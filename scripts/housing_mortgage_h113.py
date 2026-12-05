"""Actual official ECB monthly new housing loan interest rates, 2010 onward."""
import csv,io,json,hashlib,math,re
from collections import defaultdict
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.parse import urlparse
AREAS="U2 AT BE CY DE EE ES FI FR GR HR IE IT LT LU LV MT NL PT SI SK".split()
URL="https://data-api.ecb.europa.eu/service/data/MIR/M."+"+".join(AREAS)+".B.A2C.A.R.A.2250.EUR.N?startPeriod=2010-01&format=csvdata"
DIM={"FREQ":"M","BS_REP_SECTOR":"B","BS_ITEM":"A2C","MATURITY_NOT_IRATE":"A","DATA_TYPE_MIR":"R","AMOUNT_CAT":"A","BS_COUNT_SECTOR":"2250","CURRENCY_TRANS":"EUR","IR_BUS_COV":"N"}
def review(raw):
    reader=csv.DictReader(io.StringIO(raw.decode("utf-8-sig")),strict=True)
    fields=reader.fieldnames or []
    if not (set(DIM)|{"KEY","REF_AREA","TIME_PERIOD","OBS_VALUE","OBS_STATUS","UNIT_MULT"}) <= set(fields) or len(fields)!=len(set(fields)):raise ValueError("schema "+str(fields))
    groups=defaultdict(list);seen=set();missing=0
    for i,r in enumerate(reader):
        if i>=10000 or None in r or any(v is None for v in r.values()):raise ValueError("row bounds")
        area,p=r["REF_AREA"],r["TIME_PERIOD"]
        if r["UNIT_MULT"]!="0" or area not in AREAS or any(r[k]!=v for k,v in DIM.items()) or r["KEY"]!="MIR.M."+area+".B.A2C.A.R.A.2250.EUR.N" or not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])",p) or not "2010-01"<=p<="2026-12":raise ValueError("scope "+str({k:r.get(k) for k in DIM}))
        if (area,p) in seen:raise ValueError("duplicate period")
        seen.add((area,p))
        if not r["OBS_VALUE"]:missing+=1;continue
        v=float(r["OBS_VALUE"])
        if not math.isfinite(v) or not -5<=v<=40:raise ValueError("rate")
        groups[area].append([p,v,r["OBS_STATUS"]])
    if not groups or "U2" not in groups:raise ValueError("no source data")
    return {"schemaVersion":1,"source":"ECB MFI interest rate statistics (MIR)","sourceUrl":URL,"sourceSha256":hashlib.sha256(raw).hexdigest(),"scope":"Monthly annualised agreed rate/narrowly defined effective rate, new household housing loans in euro, all fixation periods; not APRC or existing loans","unit":"percent per annum","groups":[[k,sorted(v)] for k,v in sorted(groups.items())],"observationCount":sum(map(len,groups.values())),"missingCells":missing,"unavailableAreas":sorted(set(AREAS)-groups.keys())}
def main():
    with urlopen(Request(URL,headers={"User-Agent":"Nordl public statistics research","Accept":"text/csv"}),timeout=90) as r:
        if r.status!=200 or urlparse(r.geturl()).hostname!="data-api.ecb.europa.eu":raise ValueError("response")
        raw=r.read(8*1024*1024+1)
    if not 0<len(raw)<=8*1024*1024:raise ValueError("size")
    d=review(raw)
    out=Path("h113-mortgage-review");out.mkdir(exist_ok=True)
    s=json.dumps(d,ensure_ascii=True,separators=(",",":"),allow_nan=False)
    (out/"mortgage.json").write_text(s+"\n");(out/"source.csv").write_bytes(raw)
    print("H113_ACQUIRED "+json.dumps({"rows":d["observationCount"],"areas":len(d["groups"]),"missing":d["missingCells"],"sha256":d["sourceSha256"],"snapshotSha256":hashlib.sha256(s.encode()).hexdigest(),"unavailableAreas":d["unavailableAreas"],"coverage":[{"area":k,"count":len(v),"first":v[0],"last":v[-1],"fiveYearsBefore":next((x for x in v if x[0]==str(int(v[-1][0][:4])-5)+v[-1][0][4:]),None)} for k,v in d["groups"]]}),flush=True)
    for i in range(0,len(s),6000):print("H113_CHUNK "+json.dumps({"offset":i,"content":s[i:i+6000]}),flush=True)
if __name__=="__main__":main()
