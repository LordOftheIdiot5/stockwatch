"""CF02d: bounded structural source review of three public-domain USGS DS140 workbooks.
Candidate numeric cells are not admitted observations. No remote storage or public projection.
"""
import hashlib,io,json,math,re,sys,zipfile
from urllib.request import Request,build_opener,HTTPRedirectHandler
from openpyxl import load_workbook
from datetime import datetime,timezone

BASE="https://d9-wret.s3.us-west-2.amazonaws.com/assets/palladium/production/s3fs-public/media/files/"
PAGE="https://www.usgs.gov/media/files/"
SOURCES={
    "lithium":(2021,"ds140-lithium-2021.xlsx",PAGE+"lithium-historical-statistics-data-series-140"),
    "nickel":(2019,"ds140-nickel-2019.xlsx",PAGE+"nickel-historical-statistics-data-series-140"),
    "rare_earths":(2020,"ds140-rare-earths-2020.xlsx",PAGE+"rare-earths-historical-statistics-data-series-140")}
MAX=2*1024*1024
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def check(ok,reason):
    if not ok:raise ValueError(reason)
def year(v,limit):
    if type(v) is int and 1800<=v<=limit:return v
    if isinstance(v,str) and re.fullmatch(r"[12][0-9]{3}",v.strip()):
        y=int(v.strip());return y if 1800<=y<=limit else None
    return None
def labels(row):
    # Source metadata only. Never copy numeric cells or free-form notes in logs.
    return [{"column":i+1,"text":" ".join(v.split())[:180]} for i,v in enumerate(row)
        if isinstance(v,str) and v.strip() and not re.fullmatch(r"[\d.,+-]+",v.strip())][:24]
def inspect(raw,key):
    edition,filename,page=SOURCES[key]
    check(0<len(raw)<=MAX,"download bound")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        info=z.infolist()
        check(len(info)<=128 and sum(x.file_size for x in info)<=32*1024*1024
            and all(x.file_size<=16*1024*1024 and not x.flag_bits&1 for x in info),"zip bound")
        check(not any("vbaproject" in x.filename.lower() for x in info),"macro workbook")
    book=load_workbook(io.BytesIO(raw),read_only=True,data_only=True,keep_links=False)
    sheets=[];candidates=[]
    try:
        check(0<len(book.sheetnames)<=16,"sheet count")
        for sheet in book:
            check((sheet.max_row or 0)<=2000 and (sheet.max_column or 0)<=128,"sheet dimension")
            rows=[]
            for row in sheet.iter_rows(values_only=True):
                check(len(rows)<2000 and len(row)<=128,"sheet bounds")
                check(all(not isinstance(v,str) or len(v)<=32000 for v in row),"cell bound")
                rows.append(row)
            cols=max(map(len,rows),default=0)
            sheets.append({"name":sheet.title,"rows":len(rows),"columns":cols})
            for col in range(min(cols,8)):
                hits=[(i,year(row[col],edition)) for i,row in enumerate(rows) if len(row)>col and year(row[col],edition) is not None]
                # Detect runs of consecutive annual rows; do not infer units or series.
                runs=[];run=[]
                for i,y in hits:
                    if run and (i!=run[-1][0]+1 or y!=run[-1][1]+1):
                        if len(run)>=10:runs.append(run)
                        run=[]
                    run.append((i,y))
                if len(run)>=10:runs.append(run)
                for run in runs:
                    start=run[0][0];end=run[-1][0]
                    numeric=sum(type(v) in (int,float) and math.isfinite(v) for i,_ in run for j,v in enumerate(rows[i]) if j!=col)
                    candidates.append({"sheet":sheet.title,"yearColumn":col+1,"firstRow":start+1,"lastRow":end+1,
                        "firstYear":run[0][1],"lastYear":run[-1][1],"yearRows":len(run),
                        "numericCellsUnclassified":numeric,
                        "precedingLabels":[{"row":i+1,"labels":labels(rows[i])} for i in range(max(0,start-7),start) if labels(rows[i])]})
            # Some workbooks use years as column headers, not row labels.
            for i,row in enumerate(rows[:30]):
                run=[];runs=[]
                for j,v in enumerate(row):
                    y=year(v,edition)
                    if y is None or (run and y!=run[-1][1]+1):
                        if len(run)>=10:runs.append(run)
                        run=[]
                    if y is not None:run.append((j,y))
                if len(run)>=10:runs.append(run)
                for run in runs:
                    candidates.append({"sheet":sheet.title,"yearHeaderRow":i+1,"firstColumn":run[0][0]+1,"lastColumn":run[-1][0]+1,
                        "firstYear":run[0][1],"lastYear":run[-1][1],"yearColumns":len(run),"orientation":"horizontal_review_required"})
        check(len(candidates)<=64,"candidate bound")
        check(bool(candidates),"no annual grid candidate")
    finally:book.close()
    return {"id":key,"edition":edition,"sourceUrl":BASE+filename,"rightsEvidence":page,
        "sourcePageUsage":"Public Domain","sourceSha256":hashlib.sha256(raw).hexdigest(),"sourceBytes":len(raw),
        "sheets":sheets,"annualGridCandidates":candidates,"scope":"structural_review_only",
        "unitDefinitionsVerified":False,"admittedObservations":0,"archiveWritten":False,"publicPublication":False}
def fetch_raw(key):
    url=BASE+SOURCES[key][1]
    with build_opener(NoRedirect()).open(Request(url,headers={"User-Agent":"Nordl USGS historical statistics research","Accept":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}),timeout=30) as resp:
        check(resp.status==200 and resp.geturl()==url,"source response")
        raw=resp.read(MAX+1)
    return raw
def fetch(key):
    return inspect(fetch_raw(key),key)
def main():
    failed=0
    for key in SOURCES:
        try:print("CF02_USGS_STRUCTURE "+json.dumps(fetch(key),sort_keys=True),flush=True)
        except Exception as exc:
            failed+=1
            print("CF02_USGS_FAILED "+json.dumps({"id":key,"reason":str(exc) if isinstance(exc,ValueError) and str(exc) in {"download bound","zip bound","macro workbook","sheet count","sheet dimension","sheet bounds","cell bound","candidate bound","no annual grid candidate","source response"} else type(exc).__name__}),flush=True)
    return int(bool(failed))
if __name__=="__main__":sys.exit(main())
