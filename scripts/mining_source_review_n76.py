"""Bounded discovery of the official CC0 USGS MCS CSV; no production writes."""
import csv,hashlib,io,json,re
from collections import Counter
from decimal import Decimal,InvalidOperation
from urllib.parse import urlsplit,parse_qs
from urllib.request import Request,build_opener,HTTPRedirectHandler
from urllib.error import HTTPError
ROOT="https://www.sciencebase.gov/catalog/item/"
ITEM="696a75d5d4be0228872d3bf8"
FILENAME="MCS2026_Commodities_Data.csv"
MAX=16*1024*1024
FIELDS=["MCS chapter","Section","Commodity","Country","Statistics","Statistics_detail","Unit","Year","Value","Notes","Is critical mineral 2025","Other notes"]
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def get(url,limit):
    p=urlsplit(url)
    if p.scheme!="https" or p.hostname!="www.sciencebase.gov" or p.username or p.password or p.port or p.fragment:raise ValueError("source URL")
    with build_opener(NoRedirect()).open(Request(url,headers={"User-Agent":"Nordl public mineral statistics research (https://stocks.nordl.dev/)","Accept-Encoding":"identity"}),timeout=45) as r:
        if r.status!=200 or r.geturl()!=url:raise ValueError("source response")
        raw=r.read(limit+1)
    if not 0<len(raw)<=limit:raise ValueError("source size")
    return raw
def choose(doc):
    if doc.get("id")!=ITEM or "Mineral Commodity Summaries 2026" not in doc.get("title",""):raise ValueError("catalog identity")
    files=[f for f in doc.get("files",[]) if f.get("name")==FILENAME]
    if len(files)!=1:raise ValueError("CSV not advertised in catalog")
    f=files[0];u=f.get("url","");p=urlsplit(u)
    q=parse_qs(p.query)
    # Exact official catalog association, observed file endpoint and f/name selector.
    if p.scheme!="https" or p.hostname!="www.sciencebase.gov" or p.username or p.password or p.port or p.fragment or p.path!="/catalog/file/get/"+ITEM:raise ValueError("download identity")
    # ScienceBase supplies an opaque f selector, linked to the exact named file
    # in the verified catalog item. Do not construct or interpret it as a filename.
    opaque=q.get("f",[])
    if len(q)!=1 or not (q.get("name")==[FILENAME] or (len(opaque)==1 and 0<len(opaque[0])<=512 and not any(ord(c)<32 or ord(c)==127 for c in opaque[0]))):raise ValueError("download identity")
    return u

def review(raw):
    try:text=raw.decode("utf-8-sig");encoding="utf-8-sig"
    except UnicodeDecodeError:
        text=raw.decode("cp1252");encoding="cp1252"
    r=csv.DictReader(io.StringIO(text),strict=True)
    if r.fieldnames!=FIELDS:raise ValueError("CSV header changed")
    counts=Counter();sections=Counter();years=Counter();chapters=set();units=set();countries=set()
    for x in r:
        counts["rows"]+=1
        if counts["rows"]>100000 or None in x or any(v is None for v in x.values()):raise ValueError("row bounds")
        if not x["MCS chapter"].strip() or not x["Unit"].strip():counts["missingLabelOrUnit"]+=1
        chapters.add(x["MCS chapter"].strip());sections[x["Section"].strip()]+=1;units.add(x["Unit"].strip())
        if x["Country"].strip():countries.add(x["Country"].strip())
        year=x["Year"].strip()
        years[year if re.fullmatch(r"20\d\d",year) else "other"]+=1
        try:
            n=Decimal(x["Value"].strip().replace(",",""))
            if not n.is_finite():raise InvalidOperation()
            counts["numeric"]+=1
        except InvalidOperation:counts["nonNumericOrMissing"]+=1
        if x["Notes"].strip() or x["Other notes"].strip():counts["withNotes"]+=1
    if not counts["rows"]:raise ValueError("empty CSV")
    return {"counts":dict(counts),"chapters":len(chapters-{""}),"countryLabels":len(countries),"units":len(units-{""}),"sections":dict(sections),"years":dict(years),"sha256":hashlib.sha256(raw).hexdigest(),"sourceDOI":"10.5066/P1WKQ63T","encoding":encoding,"published":False}
def main():
    doc=json.loads(get(ROOT+ITEM+"?format=json",2*1024*1024))
    url=choose(doc)
    print("N76_MINING_CATALOG "+json.dumps({"id":ITEM,"csvAdvertised":True}),flush=True)
    print("N76_MINING_REVIEW "+json.dumps(review(get(url,MAX))),flush=True)
if __name__=="__main__":
    try:main()
    except HTTPError as e:print("N76_MINING_HTTP "+str(e.code),flush=True);raise SystemExit(1)
    except Exception as e:
        allowed={"source URL","source response","source size","catalog identity","CSV not advertised in catalog","download identity","CSV header changed","row bounds","empty CSV"}
        print("N76_MINING_FAILURE "+json.dumps({"type":type(e).__name__,"reason":str(e) if type(e) is ValueError and str(e) in allowed else "unclassified"}),flush=True);raise SystemExit(1)
