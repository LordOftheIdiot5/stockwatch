"""Read-only Eurostat capital-city HPI pilot. No national proxy or asking-price substitution."""
import json,re,math,hashlib
from urllib.request import Request,urlopen
from collections import Counter
URL="https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/prc_hpi_cap_a?lang=en"
MAX=8*1024*1024
def categories(doc,dim):
    c=doc["dimension"][dim]["category"];ix=c["index"]
    if isinstance(ix,list):ix={code:i for i,code in enumerate(ix)}
    if not isinstance(ix,dict) or sorted(ix.values())!=list(range(len(ix))):raise ValueError("category order")
    return [k for k,v in sorted(ix.items(),key=lambda x:x[1])],c.get("label",{})
def review(doc):
    dims=doc["id"];sizes=doc["size"]
    if doc.get("class")!="dataset" or len(dims)!=len(sizes) or len(set(dims))!=len(dims) or not {"unit","time"}<=set(dims) or not ({"cities","city","geo"}&set(dims)):raise ValueError("dimensions")
    if math.prod(sizes)>2000000 or any(type(n)!=int or n<=0 for n in sizes):raise ValueError("size")
    cats={d:categories(doc,d) for d in dims}
    if any(len(cats[d][0])!=n for d,n in zip(dims,sizes)):raise ValueError("category size")
    geo=next(d for d in dims if d in {"cities","city","geo"})
    values=doc["value"];status=doc.get("status",{})
    if isinstance(values,list):values={str(i):v for i,v in enumerate(values) if v is not None}
    if not isinstance(values,dict):raise ValueError("values")
    counts=Counter();cities=set();years=set();units=Counter();flags=Counter()
    for key,v in values.items():
        if not re.fullmatch(r"0|[1-9][0-9]*",key) or int(key)>=math.prod(sizes):raise ValueError("index")
        if type(v) not in (int,float) or not math.isfinite(v):raise ValueError("nonfinite")
        pos=int(key);coord={}
        for d,n in reversed(list(zip(dims,sizes))):coord[d]=cats[d][0][pos%n];pos//=n
        year=coord["time"]
        if not re.fullmatch(r"\d{4}",year):raise ValueError("time")
        cities.add(coord[geo]);years.add(year);units[coord["unit"]]+=1
        flag=status.get(key,"") if isinstance(status,dict) else ""
        if flag:flags[flag]+=1
        counts["numeric"]+=1
    if not counts["numeric"]:raise ValueError("no observations")
    return {"dataset":"prc_hpi_cap_a","dimensions":dims,"observations":counts["numeric"],"geographyDimension":geo,"observedGeographies":[{"code":k,"label":cats[geo][1].get(k,k)} for k in sorted(cities)],"years":sorted(years),"units":dict(units),"unitLabels":cats["unit"][1],"flags":dict(flags),"updated":doc.get("updated"),"published":False}
def main():
    with urlopen(Request(URL,headers={"User-Agent":"Nordl public statistics research","Accept":"application/json"}),timeout=45) as r:
        if r.status!=200 or r.geturl()!=URL:raise ValueError("response")
        raw=r.read(MAX+1)
    if not 0<len(raw)<=MAX:raise ValueError("bound")
    print("N77_HOUSING_SOURCE "+json.dumps(review(json.loads(raw))|{"sha256":hashlib.sha256(raw).hexdigest()},ensure_ascii=False),flush=True)
if __name__=="__main__":main()
