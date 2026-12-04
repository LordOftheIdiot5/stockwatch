"""Bounded review of official USGS CC0 US facility data release.
Metadata and schema counts only. No raw location or ownership publication.
"""
import csv,io,json,hashlib,re,zipfile
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
from urllib.request import Request,build_opener,HTTPRedirectHandler
ITEM="6a3edaf71ba49b7c2e263528"
CAT="https://www.sciencebase.gov/catalog/item/"+ITEM+"?format=json"
MAX=64*1024*1024
TITLE="Mines, smelters, refineries, and recycling facilities in the United States"
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def get(u,limit):
    with build_opener(NoRedirect()).open(Request(u,headers={"User-Agent":"Nordl public minerals research","Accept-Encoding":"identity"}),timeout=60) as r:
        if r.status!=200 or r.geturl()!=u:raise ValueError("response")
        raw=r.read(limit+1)
    if not 0<len(raw)<=limit:raise ValueError("size")
    return raw
def catalog(doc):
    if doc.get("id")!=ITEM or doc.get("title","").casefold()!=TITLE.casefold():raise ValueError("catalog identity")
    files=doc.get("files",[])
    if not isinstance(files,list) or not 1<=len(files)<=50:raise ValueError("catalog files")
    out=[]
    for f in files:
        name=f.get("name","");url=f.get("url","")
        if not isinstance(name,str) or not re.fullmatch(r"[A-Za-z0-9 _,.-]{1,200}",name):continue
        if not name.lower().endswith((".csv",".zip",".xlsx",".geojson")):continue
        p=urlsplit(url);q=parse_qs(p.query)
        if p.scheme!="https" or p.hostname!="www.sciencebase.gov" or p.username or p.password or p.port or p.fragment or p.path!="/catalog/file/get/"+ITEM:raise ValueError("file URL")
        if len(q)!=1 or not(q.get("name")==[name] or (len(q.get("f",[]))==1 and 0<len(q["f"][0])<=512 and not any(ord(c)<32 for c in q["f"][0]))):raise ValueError("file selector")
        out.append((name,url))
    return out
def csv_review(raw):
    try:s=raw.decode("utf-8-sig");enc="utf-8"
    except UnicodeDecodeError:s=raw.decode("cp1252");enc="cp1252"
    reader=csv.reader(io.StringIO(s),strict=True);header=next(reader)
    if not 2<=len(header)<=150 or len(set(header))!=len(header):raise ValueError("CSV schema")
    count=0;empty=[0]*len(header)
    for row in reader:
        if not row:continue
        if len(row)!=len(header) or count>=100000:raise ValueError("row bounds")
        count+=1
        for i,v in enumerate(row):
            if not v.strip():empty[i]+=1
    return {"format":"csv","fields":header,"rows":count,"nonemptyByField":{h:count-empty[i] for i,h in enumerate(header)},"encoding":enc}
def review(name,raw):
    if name.lower().endswith(".csv"):return [csv_review(raw)]
    if name.lower().endswith(".geojson"):
        d=json.loads(raw)
        if d.get("type")!="FeatureCollection" or not 1<=len(d.get("features",[]))<=100000:raise ValueError("geo schema")
        return [{"format":"geojson","features":len(d["features"]),"fields":sorted({k for f in d["features"] for k in f.get("properties",{})}),"geometryTypes":sorted({str(f.get("geometry",{}).get("type")) for f in d["features"] if f.get("geometry")})}]
    if name.lower().endswith(".xlsx"):
        from openpyxl import load_workbook
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if len(z.infolist())>100 or sum(x.file_size for x in z.infolist())>128*1024*1024:raise ValueError("workbook bound")
        book=load_workbook(io.BytesIO(raw),read_only=True,data_only=True,keep_links=False)
        try:
            out=[]
            for sheet in book.worksheets:
                if (sheet.max_row or 0)>100000 or (sheet.max_column or 0)>150:raise ValueError("worksheet bound")
                populated=0;header=None;header_row=None;counts=None
                for i,row in enumerate(sheet.iter_rows(values_only=True),1):
                    if i>100000 or len(row)>150:raise ValueError("worksheet bounds")
                    if not any(v is not None and str(v).strip() for v in row):continue
                    if header is None:
                        # identify column labels rather than title lines
                        labels=[str(v).strip() if v is not None else "" for v in row]
                        if sum(bool(v) for v in labels)<3:continue
                        header=labels;header_row=i;counts=[0]*len(labels);continue
                    populated+=1
                    for j,v in enumerate(row):
                        if v is not None and str(v).strip():counts[j]+=1
                out.append({"format":"xlsx","sheet":sheet.title,"headerRow":header_row,"fields":header,"rowsAfterHeader":populated,"nonemptyCounts":counts})
            return out
        finally:book.close()
    if name.lower().endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            files=z.infolist()
            if len(files)>100 or sum(x.file_size for x in files)>128*1024*1024:raise ValueError("archive bound")
            out=[]
            for x in files:
                if x.is_dir():continue
                if x.filename.lower().endswith(".csv"):
                    out.append({"member":Path(x.filename).name,**csv_review(z.read(x))})
            if not out:out=[{"format":"archive inventory","members":[Path(x.filename).name for x in files[:50]]}]
            return out
    raise ValueError("format")
def main():
    doc=json.loads(get(CAT,4*1024*1024))
    files=catalog(doc)
    print("N78_FACILITY_CATALOG "+json.dumps({"id":ITEM,"files":[{"name":f.get("name"),"size":f.get("size")} for f in doc["files"]],"supported":[n for n,_ in files]}),flush=True)
    if not files:raise ValueError("no supported file")
    reports=[]
    for name,u in files[:4]:
        raw=get(u,MAX)
        reports.append({"name":name,"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw),"review":review(name,raw)})
    print("N78_FACILITY_RESULT "+json.dumps({"sourceDOI":"10.5066/P1BUPUAM","license":"CC0-1.0","files":reports,"published":False}),flush=True)
if __name__=="__main__":main()
