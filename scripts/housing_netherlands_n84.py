"""Bounded CBS StatLine annual municipality purchase-price acquisition review."""
import json,hashlib,re
from urllib.request import Request,urlopen
from urllib.parse import urlencode,urlparse
BASE="https://opendata.cbs.nl/ODataApi/OData/83625ENG/"
PAGE="https://www.cbs.nl/en-gb/figures/detail/83625ENG"
TARGET={"GM0363":"Amsterdam","GM0599":"Rotterdam","GM0518":"'s-Gravenhage","GM0344":"Utrecht","GM0772":"Eindhoven","GM0014":"Groningen","GM0855":"Tilburg","GM0758":"Breda","GM0202":"Arnhem","GM0268":"Nijmegen","GM0392":"Haarlem","GM0546":"Leiden","GM0935":"Maastricht","GM0193":"Zwolle","GM0307":"Amersfoort"}
MAX=4*1024*1024
def read(url):
    p=urlparse(url)
    if p.scheme!="https" or p.hostname!="opendata.cbs.nl" or not p.path.startswith("/ODataApi/OData/83625ENG/"):raise ValueError("source URL")
    with urlopen(Request(url,headers={"User-Agent":"Nordl public statistics research","Accept":"application/json"}),timeout=45) as r:
        if r.status!=200:raise ValueError("response")
        raw=r.read(MAX+1)
    if not 0<len(raw)<=MAX:raise ValueError("response size")
    return json.loads(raw),hashlib.sha256(raw).hexdigest()
def get(entity,params=None):
    if entity not in {"Regions","Periods","DataProperties","TypedDataSet","TableInfos"}:raise ValueError("entity")
    return read(BASE+entity+("?"+urlencode(params) if params else ""))
def values(d):
    if not isinstance(d.get("value"),list) or d.get("odata.nextLink") or d.get("@odata.nextLink"):raise ValueError("incomplete page")
    return d["value"]
def select(regions,periods,properties):
    r={}
    for x in regions:
        code=str(x["Key"]).strip()
        if code not in TARGET:continue
        name=x["Title"]
        if not re.fullmatch(r"GM[0-9]{4}",code) or name not in {TARGET[code],TARGET[code]+" (municipality)"}:raise ValueError("municipality identity")
        if code in r:raise ValueError("duplicate geography")
        r[code]={"key":x["Key"],"label":name}
    if set(r)!=set(TARGET):raise ValueError("missing municipality: "+str(sorted(set(TARGET)-set(r))))
    p={}
    for x in periods:
        code=str(x["Key"]).strip()
        if re.fullmatch(r"20(1[5-9]|2[0-5])JJ00",code):p[code]=x["Key"]
    if len(p)!=11:raise ValueError("period coverage")
    metric=[x for x in properties if x.get("Title","").strip().lower()=="average purchase price" and str(x.get("Unit","")).lower().strip() in {"euro","euros"}]
    if len(metric)!=1 or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*",metric[0]["Key"]):raise ValueError("measure identity")
    return r,p,metric[0]["Key"]
def normalize(rows,r,p,metric):
    seen=set();out=[];missing=[]
    for row in rows:
        code=row["Regions"].strip();period=row["Periods"].strip();key=(code,period)
        if code not in r or period not in p or key in seen:raise ValueError("unexpected record")
        seen.add(key)
        v=row[metric]
        if v is None:missing.append(key);continue
        if type(v) not in (int,float) or not 0<v<100000000:raise ValueError("invalid price")
        out.append([code,r[code]["label"],period[:4],v])
    if len(seen)!=len(r)*len(p):raise ValueError("incomplete source result")
    return out,missing
def main():
    hashes={};data={}
    for entity in ("Regions","Periods","DataProperties","TableInfos"):
        doc,h=get(entity);hashes[entity]=h;data[entity]=values(doc)
    print("N84_CBS_META "+json.dumps({"regions":[x for x in data["Regions"] if str(x.get("Key","")).strip() in TARGET],"periods":data["Periods"][-15:],"properties":data["DataProperties"],"table":data["TableInfos"]},ensure_ascii=True),flush=True)
    table=data["TableInfos"]
    if len(table)!=1 or table[0].get("Identifier")!="83625ENG" or "Reproduction is permitted, provided Statistics Netherlands is quoted as the source." not in table[0].get("Description",""):raise ValueError("table identity or reproduction terms")
    r,p,metric=select(data["Regions"],data["Periods"],data["DataProperties"])
    rows=[]
    for code,g in r.items():
        filt="Regions eq '"+g["key"]+"' and ("+" or ".join("Periods eq '"+v+"'" for v in p.values())+")"
        doc,h=get("TypedDataSet",{"$filter":filt,"$select":"Regions,Periods,"+metric,"$top":100});hashes[code]=h;rows.extend(values(doc))
    out,missing=normalize(rows,r,p,metric)
    print("N84_CBS_RESULT "+json.dumps({"source":"CBS StatLine 83625ENG","sourceUrl":PAGE,"metric":metric,"rights":"Reproduction permitted with Statistics Netherlands attribution","modified":table[0]["Modified"],"unit":"EUR/dwelling","period":"2015–2025","numericRows":len(out),"missing":missing,"sourceHashes":hashes,"rows":out,"published":False},ensure_ascii=True),flush=True)
if __name__=="__main__":main()
