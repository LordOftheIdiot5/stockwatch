"""Official UK HPI September 2026 aggregate city/local authority snapshot.
No individual transactions or addresses; retain price in GBP, never GBP/m2.
"""
import argparse,csv,hashlib,io,json,re
from datetime import datetime,timezone
from decimal import Decimal,InvalidOperation
from pathlib import Path
from urllib.request import Request,urlopen
URL="https://publicdata.landregistry.gov.uk/market-trend-data/house-price-index-data/UK-HPI-full-file-2026-09.csv"
PAGE="https://www.gov.uk/government/statistical-data-sets/uk-house-price-index-data-downloads-september-2026"
ATTR="Contains HM Land Registry data © Crown copyright and database right 2020. This data is licensed under the Open Government Licence v3.0."
TARGET={"E12000007":("London","region"),"E08000003":("Manchester","local authority"),"E08000025":("Birmingham","local authority"),"E08000035":("Leeds","local authority"),"E08000012":("Liverpool","local authority"),"E08000039":("Sheffield","local authority"),"E06000023":("City of Bristol","local authority"),"E08000021":("Newcastle upon Tyne","local authority"),"E06000018":("City of Nottingham","local authority"),"E06000016":("Leicester","local authority"),"S12000036":("City of Edinburgh","council area"),"S12000049":("City of Glasgow","council area"),"W06000015":("Cardiff","local authority"),"E09000007":("Camden","London borough"),"E09000020":("Kensington and Chelsea","London borough"),"E09000033":("City of Westminster","London borough"),"E09000012":("Hackney","London borough"),"E09000030":("Tower Hamlets","London borough"),"E09000022":("Lambeth","London borough"),"E09000028":("Southwark","London borough")}
MAX=128*1024*1024
def period(s):
    for fmt in ("%d/%m/%Y","%Y-%m-%d","%Y-%m"):
        try:return datetime.strptime(s,fmt).strftime("%Y-%m")
        except ValueError:pass
    raise ValueError("date")
def normalize(raw,stamp,start="2025-01",end="2026-09",max_rows=4000):
    if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])",start) or not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])",end) or start>end or not 1<=max_rows<=20000:raise ValueError("review window")
    try:text=raw.decode("utf-8-sig")
    except UnicodeDecodeError:text=raw.decode("cp1252")
    reader=csv.DictReader(io.StringIO(text),strict=True)
    if not reader.fieldnames:raise ValueError("header")
    norm={re.sub(r"[^a-z0-9]","",x.lower()):x for x in reader.fieldnames}
    required={"date","regionname","areacode","averageprice","index","salesvolume","detachedprice","semidetachedprice","terracedprice","flatprice"}
    print("N78_UK_FIELDS "+json.dumps(reader.fieldnames),flush=True)
    if len(norm)!=len(reader.fieldnames) or not required<=norm.keys():raise ValueError("source columns")
    rows=[];seen=set();count=0;missing=0;name_codes=set();mismatches=set()
    metrics=[("averageprice","All property types","price-gbp"),("index","All property types","index-uk"),("salesvolume","All property types","sales"),("detachedprice","Detached houses","price-gbp"),("semidetachedprice","Semi-detached houses","price-gbp"),("terracedprice","Terraced houses","price-gbp"),("flatprice","Flats and maisonettes","price-gbp")]
    for r in reader:
        count+=1
        if count>500000 or None in r or any(v is None for v in r.values()):raise ValueError("row bounds")
        code=r[norm["areacode"]].strip()
        actual=r[norm["regionname"]].strip()
        if actual.casefold()=="sheffield":name_codes.add(code)
        if code not in TARGET:continue
        name,scope=TARGET[code];actual=r[norm["regionname"]].strip()
        if actual.casefold()!=name.casefold():
            mismatches.add((code,name,actual))
            continue
        d=period(r[norm["date"]].strip())
        if not start<=d<=end:continue
        if (code,d) in seen:raise ValueError("duplicate geography period")
        seen.add((code,d))
        for column,segment,metric in metrics:
            x=r[norm[column]].strip()
            if x in {"",":","..","NA","N/A"}:missing+=1;continue
            try:v=Decimal(x)
            except InvalidOperation:raise ValueError("value")
            if not v.is_finite() or v<0 or (metric!="sales" and v<=0) or (metric=="sales" and v!=v.to_integral_value()):raise ValueError("value scope")
            rows.append(["UK",code,actual,scope,segment,d,metric,float(v),"","revision possible"])
    print("N78_UK_IDENTITY_REVIEW "+json.dumps({"missingCodes":sorted(set(TARGET)-{r[1] for r in rows}),"sheffieldSourceCodes":sorted(name_codes),"mismatches":sorted(mismatches)}),flush=True)
    if not rows or len(rows)>max_rows:raise ValueError("target coverage")
    return {"schemaVersion":1,"retrievedAt":stamp,"fields":["source","geoCode","geography","geoType","segment","period","metric","value","flag","periodStatus"],"sources":{"UK":{"name":"UK House Price Index, September 2026 release","url":PAGE,"license":"OGL v3.0","attribution":ATTR,"sha256":hashlib.sha256(raw).hexdigest(),"notes":"Mix-adjusted average price in GBP per dwelling, not price per m². HPI January 2023=100. Recent months and sales counts subject to revision."}},"rows":rows,"sourceRows":count,"missingCells":missing}
def main():
    a=argparse.ArgumentParser();a.add_argument("--out",required=True);args=a.parse_args()
    with urlopen(Request(URL,headers={"User-Agent":"Nordl public statistics research","Accept-Encoding":"identity"}),timeout=90) as r:
        if r.status!=200 or r.geturl()!=URL:raise ValueError("source response")
        raw=r.read(MAX+1)
    if not 0<len(raw)<=MAX:raise ValueError("source size")
    d=normalize(raw,datetime.now(timezone.utc).isoformat())
    s=json.dumps(d,ensure_ascii=True,separators=(",",":"),allow_nan=False)
    Path(args.out).write_text(s+"\n",encoding="utf-8")
    print("N78_UK_RESULT "+json.dumps({"rows":len(d["rows"]),"sourceRows":d["sourceRows"],"geographies":sorted({r[2] for r in d["rows"]}),"missingCells":d["missingCells"],"latestPrices":[r for r in d["rows"] if r[5]=="2026-09" and r[4]=="All property types" and r[6]=="price-gbp"],"sha256":hashlib.sha256(s.encode()).hexdigest()}),flush=True)
    for i in range(0,len(s),6000):print("N78_UK_CHUNK "+json.dumps({"offset":i,"text":s[i:i+6000]}),flush=True)
if __name__=="__main__":main()
