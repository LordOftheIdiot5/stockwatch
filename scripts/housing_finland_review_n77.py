"""Official StatFin monthly existing housing-company dwelling transaction-price pilot."""
import json,re,math,hashlib
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from collections import Counter
BASE="https://pxdata.stat.fi/PxWeb/api/v1/en/StatFin/ashi/"
URLS=[BASE+"15iq.px",BASE+"statfin_ashi_pxt_15iq.px"]
MAX=4*1024*1024
def get(url,body=None):
    data=None if body is None else json.dumps(body).encode()
    req=Request(url,data=data,headers={"User-Agent":"Nordl public statistics research","Content-Type":"application/json","Accept":"application/json"})
    with urlopen(req,timeout=40) as r:
        if r.status!=200 or r.geturl()!=url:raise ValueError("unexpected response")
        raw=r.read(MAX+1)
    if not 0<len(raw)<=MAX:raise ValueError("size")
    return raw
def query(meta):
    variables=meta["variables"]
    if len(variables)!=4:raise ValueError("dimensions")
    selected=[];labels={};roles={}
    for v in variables:
        code=v["code"];names=v["valueTexts"];values=v["values"]
        if len(values)!=len(names) or len(values)>1000 or len(set(values))!=len(values):raise ValueError("metadata")
        labels[code]=dict(zip(values,names))
        title=v["text"].lower()
        if title=="information":
            chosen=[k for k,n in labels[code].items() if n.startswith("Average price per square metre of old dwellings in housing companies") or n.startswith("Price index of old dwellings in housing companies (2025=100)") or n.startswith("Number of transactions of old dwellings in housing companies")]
            if len(chosen)<2:raise ValueError("metrics")
            roles["metric"]=code
        elif title=="region":
            chosen=[k for k,n in labels[code].items() if n.lower() in {"helsinki","espoo","vantaa","tampere","turku","oulu","jyväskylä","kuopio","lahti"} or n.lower().startswith("greater helsinki")]
            if not chosen:raise ValueError("regions")
            roles["region"]=code
        elif title=="month":chosen=values;roles["month"]=code
        elif title=="building type":chosen=values;roles["type"]=code
        else:raise ValueError("unknown dimension")
        selected.append({"code":code,"selection":{"filter":"item","values":chosen}})
    if len(roles)!=4 or math.prod(len(q["selection"]["values"]) for q in selected)>20000:raise ValueError("query bound")
    return {"query":selected,"response":{"format":"json-stat2"}},roles,labels
def summarize(doc,roles,labels):
    dims=doc["id"];sizes=doc["size"]
    if set(dims)!=set(roles.values()) or len(sizes)!=len(dims) or math.prod(sizes)>20000:raise ValueError("response schema")
    cats={}
    for d,n in zip(dims,sizes):
        ix=doc["dimension"][d]["category"]["index"]
        keys=ix if isinstance(ix,list) else [k for k,v in sorted(ix.items(),key=lambda x:x[1])]
        if len(keys)!=n or any(k not in labels[d] for k in keys):raise ValueError("response categories")
        cats[d]=keys
    vals=doc["value"];items=vals.items() if isinstance(vals,dict) else enumerate(vals)
    counts=Counter();geos=set();periods=set();latest={}
    for i,v in items:
        if v is None:continue
        pos=int(i)
        if not 0<=pos<math.prod(sizes) or type(v) not in (int,float) or not math.isfinite(v):raise ValueError("value")
        coords={}
        for d,n in reversed(list(zip(dims,sizes))):coords[d]=cats[d][pos%n];pos//=n
        geo=labels[roles["region"]][coords[roles["region"]]];period=coords[roles["month"]];segment=labels[roles["type"]][coords[roles["type"]]];metric=labels[roles["metric"]][coords[roles["metric"]]]
        if not re.fullmatch(r"\d{4}M(?:0[1-9]|1[0-2])",period):raise ValueError("period")
        counts[metric]+=1;geos.add(geo);periods.add(period)
        if metric.startswith("Average price per square metre") and v>0:
            k=(geo,segment)
            if k not in latest or period>latest[k]["period"]:
                latest[k]={"region":geo,"segment":segment,"period":period,"eurPerSqm":v,"preliminary":labels[roles["month"]][period].endswith("*")}
    if not latest:raise ValueError("no price levels")
    return {"source":"Statistics Finland","table":"15iq","license":"CC BY 4.0","regions":sorted(geos),"periods":sorted(periods),"numericByMetric":dict(counts),"latestPriceLevels":list(latest.values()),"published":False}
def main():
    for url in URLS:
        try:meta=json.loads(get(url));break
        except HTTPError as e:
            if e.code!=404 or url==URLS[-1]:raise
    q,roles,labels=query(meta)
    raw=get(url,q)
    print("N77_FINLAND_HOUSING "+json.dumps(summarize(json.loads(raw),roles,labels)|{"sha256":hashlib.sha256(raw).hexdigest(),"sourceURL":url},ensure_ascii=False),flush=True)
if __name__=="__main__":main()
