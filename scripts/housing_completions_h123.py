"""H123: obtain actual completed-dwelling counts, keeping national definitions separate."""
import argparse,hashlib,itertools,json,math,re
from datetime import datetime,timezone
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.parse import urlparse
SOURCES={
"NO":("https://data.ssb.no/api/v0/en/table/05940","https://www.ssb.no/en/statbank/table/05940/","Annual completed dwellings, including extensions; source-defined registration period.",["0","0301","1103","4601","5001"]),
"FI":("https://pxdata.stat.fi/PxWeb/api/v1/en/StatFin/raku/156f.px","https://pxdata.stat.fi/PxWeb/pxweb/en/StatFin/StatFin__raku/156f.px/","Monthly source-defined completed dwelling counts, not annualized.",None),
"SE":("https://api.scb.se/OV0104/v1/doris/en/ssd/BO/BO0101/BO0101A/LghReHustypAr","https://www.statistikdatabasen.scb.se/pxweb/en/ssd/START__BO__BO0101__BO0101A/LghReHustypAr/","Annual completed dwellings in newly constructed buildings.",["00","0180","1480","1280"])
}
def request(url,query=None):
    data=None if query is None else json.dumps(query).encode()
    with urlopen(Request(url,data=data,headers={"Accept":"application/json","Content-Type":"application/json","User-Agent":"Nordl statistical research"}),timeout=90) as r:
        if r.status!=200 or urlparse(r.geturl()).hostname.lower()!=urlparse(url).hostname.lower():raise ValueError("unexpected source")
        raw=r.read(8*1024*1024+1)
    if not 0<len(raw)<=8*1024*1024:raise ValueError("response size")
    return raw
def clean(s):return " ".join(s.lower().strip().split())
def pairs(v):return list(zip(v["values"],v["valueTexts"],strict=True))
def choose(v,predicate):
    matches=[k for k,label in pairs(v) if predicate(clean(label))]
    if len(matches)!=1:raise ValueError("ambiguous selector "+v["code"]+" "+str(matches))
    return matches
def select(country,metadata):
    query=[];labels={};scope={};found_geo=False;found_time=False;found_complete=False
    for v in metadata["variables"]:
        code=v["code"];text=clean(v["text"]);available=dict(pairs(v))
        if v.get("time") or text in ("year","month","time"):
            vals=[k for k in available if re.fullmatch(r"20\d\d(?:M(?:0[1-9]|1[0-2]))?",k) and 2010<=int(k[:4])<=datetime.now(timezone.utc).year]
            if not vals:raise ValueError("time selection")
            found_time=True
        elif text in ("region","area","municipality") or text.startswith("region ") or code.lower() in ("region","alue","omrade"):
            if country=="FI":
                vals=list(available)  # national and source-defined regions, not municipalities
                if not any(clean(available[k]) in ("whole country","whole of finland","finland") for k in vals):raise ValueError("national geography absent")
            else:vals=[k for k in SOURCES[country][3] if k in available]
            if not vals:raise ValueError("geography absent")
            found_geo=True
        elif (country=="NO" and code=="Byggeareal") or (country=="SE" and code=="Hustyp"):
            vals=list(available)  # retain each actual building category; no inferred total
        elif country=="NO" and code=="ContentsCode":
            vals=choose(v,lambda l:l=="buildings completed. dwellings");found_complete=True
        elif any("completed" in clean(l) and "dwelling" in clean(l) for _,l in pairs(v)):
            vals=choose(v,lambda l:"completed" in l and "dwelling" in l and not any(x in l for x in ("floor","room","area","percent","rate","average","change","index")));found_complete=True
        elif any("completed" in clean(l) or "completions" in clean(l) for _,l in pairs(v)):
            vals=choose(v,lambda l:l in ("completed","buildings completed","completed buildings","completed building","completed building projects","building completions"));found_complete=True
        elif country=="SE" and any("dwelling" in clean(l) for _,l in pairs(v)) and text in ("observations","contents","information"):
            vals=choose(v,lambda l:("dwelling" in l and not any(x in l for x in ("room","area","percent","average"))))
            if "completed dwellings" in clean(metadata["title"]):found_complete=True
        elif text in ("information","contents","observations","unit") and country=="FI":
            vals=choose(v,lambda l:l in ("number of dwellings","dwellings, number","dwellings (number)","dwellings","new dwellings (no.)"))
        else:
            vals=choose(v,lambda l:l in ("total","all","all buildings","all types of building","all types of buildings","buildings, total","total buildings","all building types","type of building, total","total, all types of building","total, all building types","total number of dwellings"))
        scope[code]=vals
        labels[code]={k:available[k] for k in vals}
        query.append({"code":code,"selection":{"filter":"item","values":vals}})
    if not (found_geo and found_time and found_complete):raise ValueError("incomplete scope")
    if math.prod(len(v) for v in scope.values())>10000:raise ValueError("too many cells")
    return {"query":query,"response":{"format":"json-stat2"}},scope,labels
def normalize(payload,scope,labels):
    ids=payload["id"];sizes=payload["size"]
    if set(ids)!=set(scope) or len(ids)!=len(set(ids)) or len(ids)!=len(sizes):raise ValueError("dimensions")
    cats={}
    for d,n in zip(ids,sizes):
        idx=payload["dimension"][d]["category"]["index"]
        if isinstance(idx,list):codes=idx
        elif isinstance(idx,dict) and sorted(idx.values())==list(range(n)):codes=sorted(idx,key=idx.get)
        else:raise ValueError("indices")
        if len(codes)!=n or len(codes)!=len(set(codes)) or set(codes)!=set(scope[d]):raise ValueError("returned scope")
        cats[d]=codes
    cells=math.prod(sizes)
    values=payload["value"];flags=payload.get("status",{})
    for store in (values,flags):
        if isinstance(store,list) and len(store)==cells:continue
        if isinstance(store,dict) and all(k.isdigit() and str(int(k))==k and int(k)<cells for k in store):continue
        raise ValueError("store")
    get=lambda store,i:store[i] if isinstance(store,list) else store.get(str(i))
    rows=[]
    for i,coords in enumerate(itertools.product(*(cats[d] for d in ids))):
        v=get(values,i);flag=get(flags,i)
        if v is None:continue
        if type(v) not in (int,float) or not math.isfinite(v) or v<0 or v!=int(v):raise ValueError("not a count")
        if flag is not None and not isinstance(flag,str):raise ValueError("flag")
        rows.append({"dimensions":{d:{"code":k,"label":labels[d][k]} for d,k in zip(ids,coords)},"count":int(v),"flag":flag or ""})
    if not rows:raise ValueError("no actual values")
    return rows,cells-len(rows)
def main():
    p=argparse.ArgumentParser();p.add_argument("country",choices=SOURCES);a=p.parse_args();country=a.country
    url,source,description,_=SOURCES[country]
    meta=request(url);metadata=json.loads(meta)
    print("H123_METADATA "+json.dumps({"country":country,"title":metadata["title"],"variables":[{"code":v["code"],"text":v["text"],"sample":pairs(v)[:20]} for v in metadata["variables"]]},ensure_ascii=True),flush=True)
    query,scope,labels=select(country,metadata)
    print("H123_QUERY "+json.dumps({"country":country,"scope":scope,"labels":labels},ensure_ascii=True),flush=True)
    raw=request(url,query)
    rows,missing=normalize(json.loads(raw),scope,labels)
    d={"schemaVersion":1,"country":country,"sourceUrl":source,"apiUrl":url,"sourceTitle":metadata["title"],"scope":description,"query":query,"labels":labels,"retrievedAt":datetime.now(timezone.utc).isoformat(),"metadataSha256":hashlib.sha256(meta).hexdigest(),"sourceSha256":hashlib.sha256(raw).hexdigest(),"publication":"private_review_only","rows":rows,"observationCount":len(rows),"missingCells":missing}
    snap=(json.dumps(d,ensure_ascii=True,separators=(",",":"),allow_nan=False)+"\n").encode()
    for name,b in (("metadata",meta),("source",raw),("normalized",snap)):Path(f"h123-{country}-{name}.json").write_bytes(b)
    print("H123_RECEIPT "+json.dumps({"country":country,"rows":len(rows),"missingCells":missing,"sourceSha256":d["sourceSha256"],"metadataSha256":d["metadataSha256"],"snapshotSha256":hashlib.sha256(snap).hexdigest(),"sample":rows[-5:]},ensure_ascii=True),flush=True)
if __name__=="__main__":main()
