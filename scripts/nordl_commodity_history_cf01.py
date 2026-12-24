"""World Bank Pink Sheet monthly commodity history: bounded source review only."""
import hashlib,io,json,math,re,sys,zipfile
from datetime import datetime,timezone
from urllib.request import Request,urlopen
from urllib.parse import urlparse
from openpyxl import load_workbook
CURRENT="https://thedocs.worldbank.org/en/doc/74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/related/CMO-Historical-Data-Monthly.xlsx"
PREVIOUS="https://thedocs.worldbank.org/en/doc/18675f1d1639c7a34d463f59263ba0a2-0050012025/related/CMO-Historical-Data-Monthly.xlsx"
MAX=16*1024*1024
TARGETS={
 "copper":("copper",),"aluminium":("aluminum","aluminium"),"nickel":("nickel",),"zinc":("zinc",),
 "iron_ore":("iron ore","iron ore, cfr spot","iron ore, cfr china","iron ore, china"),"gold":("gold",),"silver":("silver",),
 "lead":("lead",),"tin":("tin",),"platinum":("platinum",),"brent":("crude oil, brent",),"wti":("crude oil, wti",),
 "dubai":("crude oil, dubai",),"gas_europe":("natural gas, europe",),"gas_us":("natural gas, us",),
 "lng_japan":("liquefied natural gas, japan","lng, japan"),"coal_australia":("coal, australian","coal, australia"),
 "wheat_us_hrw":("wheat, us hrw",),"maize":("maize",),"urea":("urea","urea, bulk"),"potassium_chloride":("potassium chloride","potassium chloride (muriate of potash)","potassium chloride (potash)","potash")
}
CORE={"copper","aluminium","nickel","zinc","gold","silver","brent","wti"}
def norm(v):return " ".join(str(v or "").split()).strip().lower()
def source_name(v):
    # Only remove recognized trailing footnote markers, not economic qualifiers.
    return re.sub(r"\s*(?:\*{1,2}|\s+[a-z]/|\s+\([a-z]\))$","",norm(v))
def source_units(row,selected):
    result={k:str(row[i] or "").strip() if i<len(row) else "" for k,i in selected.items()}
    if all(re.fullmatch(r"\(?\s*(?:US\s*)?\$\s*/\s*[A-Za-z0-9 ._-]{1,40}\s*\)?",v,re.I) for v in result.values()):
        return result
    return None
ERRORS={"sheet bounds","header missing","ambiguous commodity column","core commodity columns missing","unit missing",
"invalid period","date scope or duplicate","unexpected commodity value","no core observations","download bound",
"workbook zip bound","sheet identity","sheet dimension","source allowlist","source response","ambiguous units"}
def failure(stage,exc):
    detail=str(exc) if isinstance(exc,ValueError) and str(exc) in ERRORS else type(exc).__name__
    print("CF01_COMMODITY_SOURCE_FAILED "+json.dumps({"stage":stage,"reason":detail},sort_keys=True),flush=True)
def month(v):
    if not isinstance(v,str):return None
    m=re.fullmatch(r"(19\d\d|20\d\d)[M-](0[1-9]|1[0-2])",v.strip())
    if not m:return None
    return int(m[1])*12+int(m[2])-1
def label(i):return f"{i//12:04d}-{i%12+1:02d}"
def parse_rows(rows,latest,normalized=None):
    head=None;units=None;selected={};seen=set();data={};blank={};prefix=[];first_data=False
    for n,row in enumerate(rows):
        if n>1500 or len(row)>200:raise ValueError("sheet bounds")
        if head is None:
            if n>15:raise ValueError("header missing")
            names=[source_name(v) for v in row]
            if "copper" not in names or "crude oil, brent" not in names:
                prefix.append(row);continue
            head=[str(v or "").strip() for v in row]
            for key,aliases in TARGETS.items():
                cols=[i for i,v in enumerate(names) if v in aliases]
                if len(cols)>1:raise ValueError("ambiguous commodity column")
                if cols:selected[key]=cols[0]
            if not CORE<=selected.keys():raise ValueError("core commodity columns missing")
            data={k:set() for k in selected};blank={k:0 for k in selected}
            for prior in prefix:
                candidate=source_units(prior,selected)
                if candidate is not None:
                    if units is not None and candidate!=units:raise ValueError("ambiguous units")
                    units=candidate
            continue
        idx=month(row[0]) if row else None
        if not first_data and idx is None and n<=18:
            candidate=source_units(row,selected)
            if candidate is not None:
                if units is not None and units!=candidate:raise ValueError("ambiguous units")
                units=candidate
                continue
        if idx is not None:
            if units is None:raise ValueError("unit missing")
            first_data=True
        if idx is None:
            if row and re.match(r"^(19|20)\d\d[M-]",str(row[0]).strip()):raise ValueError("invalid period")
            continue
        if idx in seen or idx<1960*12 or idx>latest:raise ValueError("date scope or duplicate")
        seen.add(idx)
        for k,i in selected.items():
            value=row[i] if i<len(row) else None
            if value is None or (isinstance(value,str) and norm(value) in {"","..","...","…","-","—","n/a","na"}):
                blank[k]+=1;continue
            if type(value) not in (int,float) or not math.isfinite(value) or value<0:raise ValueError("unexpected commodity value")
            data[k].add(idx)
            if normalized is not None:normalized.setdefault(k,[]).append([label(idx),value])
    if not seen or not CORE<=data.keys() or any(not data[k] for k in CORE):raise ValueError("no core observations")
    out=[]
    for k,i in selected.items():
        periods=data[k]
        if not periods:continue
        first,last=min(periods),max(periods)
        out.append({"id":k,"sourceColumn":head[i],"sourceUnit":units[k],"firstPeriod":label(first),"lastPeriod":label(last),
            "records":len(periods),"internalMissingMonths":last-first+1-len(periods),"blankSourceRows":blank[k],
            "monthsSince2005":sum(x>=2005*12 for x in periods)})
    return {"series":sorted(out,key=lambda r:r["id"]),"missingTargetColumns":sorted(set(TARGETS)-selected.keys()),
        "emptySeries":sorted(k for k in selected if not data[k]),"sourcePeriodRows":len(seen),"sourceFirstPeriod":label(min(seen)),"sourceLastPeriod":label(max(seen)),
        "numericObservations":sum(len(x) for x in data.values())}
def inspect(raw,latest,normalized=None):
    if not 0<len(raw)<=MAX:raise ValueError("download bound")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        files=archive.infolist()
        if len(files)>128 or sum(f.file_size for f in files)>128*1024*1024 or any(f.file_size>64*1024*1024 for f in files):raise ValueError("workbook zip bound")
    book=load_workbook(io.BytesIO(raw),read_only=True,data_only=True,keep_links=False)
    try:
        if "Monthly Prices" not in book.sheetnames:raise ValueError("sheet identity")
        sheet=book["Monthly Prices"]
        if sheet.max_row is not None and sheet.max_row>1500 or sheet.max_column is not None and sheet.max_column>200:raise ValueError("sheet dimension")
        result=parse_rows(sheet.iter_rows(values_only=True),latest,normalized)
        result["sheets"]=list(book.sheetnames)
    finally:book.close()
    return {**result,"sourceSha256":hashlib.sha256(raw).hexdigest(),"downloadBytes":len(raw),"frequency":"monthly","kind":"nominal_commodity_prices",
        "publicPublication":False,"archiveWritten":False,"seriesRightsReviewed":False}
def fetch(url):
    if url not in {CURRENT,PREVIOUS}:raise ValueError("source allowlist")
    with urlopen(Request(url,headers={"User-Agent":"Nordl public statistics research","Accept":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}),timeout=90) as r:
        if r.status!=200 or urlparse(r.geturl()).hostname!="thedocs.worldbank.org":raise ValueError("source response")
        raw=r.read(MAX+1)
    if not 0<len(raw)<=MAX:raise ValueError("download bound")
    return raw
def review_edition(url,latest,edition):
    try:raw=fetch(url)
    except Exception as exc:
        failure("download_"+edition,exc);raise
    print("CF01_COMMODITY_DOWNLOAD "+json.dumps({"edition":edition,"bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest(),"xlsxSignature":raw.startswith(bytes((80,75,3,4)))}),flush=True)
    try:return inspect(raw,latest)
    except Exception as exc:
        failure("workbook_"+edition,exc);raise
def main():
    now=datetime.now(timezone.utc)
    latest=now.year*12+now.month-2
    current=review_edition(CURRENT,latest,"2026")
    print("CF01_COMMODITY_SOURCE "+json.dumps({"edition":"2026",**current},sort_keys=True),flush=True)
    # A split workbook must not silently be treated as a full historical source.
    # Inspect the preceding edition separately; no splicing or double counting.
    if any(s["monthsSince2005"]<240 for s in current["series"] if s["id"] in CORE):
        previous=review_edition(PREVIOUS,latest,"2025")
        print("CF01_COMMODITY_SOURCE "+json.dumps({"edition":"2025",**previous},sort_keys=True),flush=True)
if __name__=="__main__":
    try:main()
    except Exception as exc:
        failure("review",exc)
        sys.exit(1)
