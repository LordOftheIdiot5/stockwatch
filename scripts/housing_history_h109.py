"""Acquire actual long-horizon housing records from existing official sources.
Separate Norway index and historic freeholder tables; do not splice 2025 break.
"""
import json, hashlib, math, re
from pathlib import Path
from datetime import datetime, timezone
from urllib.request import Request,urlopen
from collections import Counter,defaultdict
from housing_source_review_n77 import categories
from housing_denmark_n80 import read,select,parse,TARGET
from housing_norway_n77 import TARGET as NO_TARGET
OUT=Path("h109-housing-review")
ASOF="2026-12-05"
def get(url,body=None):
    req=Request(url,data=None if body is None else json.dumps(body).encode(),headers={"User-Agent":"Nordl public statistics research","Content-Type":"application/json","Accept":"application/json"})
    with urlopen(req,timeout=60) as r:
        if r.status!=200 or r.geturl()!=url:raise ValueError("source response")
        raw=r.read(8*1024*1024+1)
    if not 0<len(raw)<=8*1024*1024:raise ValueError("source bound")
    return raw
def acquire_no(table):
    url="https://data.ssb.no/api/v0/en/table/"+table
    rawmeta=get(url);meta=json.loads(rawmeta)
    roles={};labels={};query=[]
    for v in meta["variables"]:
        c=v["code"];keys=v["values"];names=v["valueTexts"]
        if len(keys)!=len(names) or len(set(keys))!=len(keys):raise ValueError("metadata")
        labels[c]=dict(zip(keys,names));lc=c.lower()
        if lc=="region":
            role="region";chosen=keys if table=="07221" else [k for k in keys if k in NO_TARGET and re.match(r"^"+re.escape(NO_TARGET[k])+r"(?:$|[ (–-])",labels[c][k])]
        elif lc=="contentscode":role="metric";chosen=keys
        elif lc=="tid" or v.get("time") is True:
            role="period";chosen=[k for k in keys if re.fullmatch(r"20\d\d(?:[KQ][1-4])?",k) and 2015<=int(k[:4])<=2026]
        else:
            role="segment";chosen=keys
        if not chosen or role in roles:raise ValueError("dimension "+c)
        roles[role]=c;query.append({"code":c,"selection":{"filter":"item","values":chosen}})
    if set(roles)!={"region","metric","period","segment"} or math.prod(len(q["selection"]["values"]) for q in query)>30000:raise ValueError("query scope")
    raw=get(url,{"query":query,"response":{"format":"json-stat2"}});doc=json.loads(raw)
    dims=doc["id"];sizes=doc["size"]
    if set(dims)!=set(roles.values()) or math.prod(sizes)>30000:raise ValueError("response schema")
    keys={d:categories(doc,d)[0] for d in dims}
    if any(len(keys[d])!=n or any(k not in labels[d] for k in keys[d]) for d,n in zip(dims,sizes)):raise ValueError("category order")
    rows=[];missing=0
    values=doc["value"];items=values.items() if isinstance(values,dict) else enumerate(values)
    status=doc.get("status",{})
    for pos,value in items:
        i=int(pos)
        if not 0<=i<math.prod(sizes):raise ValueError("index")
        if value is None:missing+=1;continue
        if type(value) not in (int,float) or not math.isfinite(value):raise ValueError("value")
        coords={}
        for d,n in reversed(list(zip(dims,sizes))):coords[d]=keys[d][i%n];i//=n
        geo=coords[roles["region"]];seg=labels[roles["segment"]][coords[roles["segment"]]];metric=labels[roles["metric"]][coords[roles["metric"]]]
        period=coords[roles["period"]].replace("K","Q")
        flag=status.get(str(pos),"") if isinstance(status,dict) else status[int(pos)] if isinstance(status,list) and int(pos)<len(status) else ""
        rows.append([geo,labels[roles["region"]][geo],seg,period,metric,value,flag])
    if not rows:raise ValueError("empty")
    return {"source":"Statistics Norway","table":table,"license":"CC BY 4.0","url":"https://www.ssb.no/en/statbank1/table/"+table+"/","metadataSha256":hashlib.sha256(rawmeta).hexdigest(),"sha256":hashlib.sha256(raw).hexdigest(),"fields":["geoCode","geography","segment","period","sourceMetric","value","flag"],"rows":rows,"missingCells":math.prod(sizes)-len(rows)}
def acquire_dk():
    rawmeta=read("tableinfo/BM010?lang=da&format=JSON");meta=json.loads(rawmeta)
    chosen,q=select(meta,2015)
    if len(chosen["OMR20"])!=len(TARGET):raise ValueError("municipality coverage")
    raw=read("data",q);d=parse(raw,chosen)
    return {"source":"Finans Danmark, Boligmarkedsstatistikken","table":"BM010","license":"Attribution required","url":"https://rkr.statistikbank.dk/BM010","metadataSha256":hashlib.sha256(rawmeta).hexdigest(),"sha256":hashlib.sha256(raw).hexdigest(),"fields":d["fields"],"dimensions":chosen,"rows":d["observations"],"missingCells":d["missingRows"]}
def main():
    OUT.mkdir(exist_ok=True)
    for name,fn in [("no-index",lambda:acquire_no("07221")),("no-freeholder-annual",lambda:acquire_no("06035")),("no-freeholder-quarter",lambda:acquire_no("05963")),("dk-long",acquire_dk)]:
        try:
            d=fn();s=json.dumps(d,ensure_ascii=True,separators=(",",":"),allow_nan=False);(OUT/(name+".json")).write_text(s+"\n")
            rows=d["rows"];pi=3;periods=sorted({r[pi] for r in rows})
            print("H109_ACQUIRED "+json.dumps({"name":name,"table":d["table"],"rows":len(rows),"missing":d["missingCells"],"periods":periods,"sha256":d["sha256"],"snapshotSha256":hashlib.sha256(s.encode()).hexdigest(),"examples":rows[:3],"metrics":sorted({r[4] for r in rows}) if name.startswith("no") else sorted({r[2] for r in rows}),"published":False}),flush=True)
            for i in range(0,len(s),6000):print("H109_CHUNK "+json.dumps({"name":name,"offset":i,"content":s[i:i+6000]}),flush=True)
        except Exception as e:
            print("H109_SOURCE_ERROR "+json.dumps({"name":name,"error":type(e).__name__,"detail":str(e)[:250]}),flush=True)
    if not list(OUT.glob("*.json")):raise ValueError("all sources failed")
if __name__=="__main__":main()
