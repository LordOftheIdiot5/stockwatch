"""H120: official Eurostat national income and housing cost pressure histories."""
import argparse,hashlib,itertools,json,math,re
from datetime import datetime,timezone
from pathlib import Path
from urllib.parse import urlencode,urlparse
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from housing_supply_h117 import COUNTRIES,BASE,TERMS,MAX_BYTES
SOURCES={
 "income":("ilc_di03",[
 {"freq":"A","age":"TOTAL","sex":"T","statinfo":"MED_EI","unit":"EUR"},
 {"freq":"A","age":"TOTAL","sex":"T","indic_il":"MED_E","unit":"EUR"}],
 "Annual median equivalised disposable net income, EUR per equivalised person; survey year, not gross wages or a household total."),
 "overburden":("ilc_lvho07a",[
 {"freq":"A","age":"TOTAL","sex":"T","rskpovth":"TOTAL","unit":"PC"},
 {"freq":"A","age":"TOTAL","sex":"T","incgrp":"TOTAL","unit":"PC"}],
 "Percentage of persons in households whose housing costs net of allowances exceed 40% of disposable household income net of allowances; all ages and income groups.")
}
def normalize(name,filters,payload):
    ids=payload["id"];sizes=payload["size"]
    if len(ids)!=len(set(ids)) or set(ids)!=set(filters)|{"geo","time"} or len(ids)!=len(sizes) or any(type(n) is not int or n<1 for n in sizes) or math.prod(sizes)>10000:raise ValueError("dimensions")
    cats={}
    for d,n in zip(ids,sizes):
        cat=payload["dimension"][d]["category"];idx=cat["index"]
        if isinstance(idx,list):codes=idx
        elif isinstance(idx,dict) and sorted(idx.values())==list(range(n)):codes=sorted(idx,key=idx.get)
        else:raise ValueError("category order")
        if len(codes)!=n or len(set(codes))!=n or (d in filters and codes!=[filters[d]]):raise ValueError("category scope")
        cats[d]=codes
    if not set(cats["geo"])<=COUNTRIES or any(not re.fullmatch(r"20\d\d",y) or not "2010"<=y<=str(datetime.now(timezone.utc).year) for y in cats["time"]):raise ValueError("period or geography")
    if name=="income":
        key="statinfo" if "statinfo" in filters else "indic_il"
        label=payload["dimension"][key]["category"]["label"][filters[key]].lower()
        if not all(word in label for word in ("median","equivalised","income")):raise ValueError("income label")
    elif "overburden" not in payload.get("label","").lower():raise ValueError("overburden label")
    cells=math.prod(sizes);values=payload["value"];flags=payload.get("status",{})
    for store in (values,flags):
        if isinstance(store,list):
            if len(store)!=cells:raise ValueError("dense store")
        elif isinstance(store,dict):
            if any(not k.isdigit() or str(int(k))!=k or int(k)>=cells for k in store):raise ValueError("offset")
        else:raise ValueError("store")
    get=lambda store,i:store[i] if isinstance(store,list) else store.get(str(i))
    groups={}
    for i,coords in enumerate(itertools.product(*(cats[d] for d in ids))):
        cell=dict(zip(ids,coords));v=get(values,i)
        if v is None:continue
        if type(v) not in (int,float) or not math.isfinite(v) or (not 0<=v<=100 if name=="overburden" else not 0<v<=1000000):raise ValueError("numeric observation")
        flag=get(flags,i)
        if flag is not None and not isinstance(flag,str):raise ValueError("flag")
        groups.setdefault(cell["geo"],[]).append([cell["time"],v,flag or ""])
    if not groups:raise ValueError("empty source")
    return {"schemaVersion":1,"source":"Eurostat","dataset":SOURCES[name][0],"filters":filters,"scope":SOURCES[name][2],"terms":TERMS,"sourceUpdated":payload.get("updated"),"publication":"private_review_only","series":[{"geo":g,"observations":sorted(r)} for g,r in sorted(groups.items())],"observationCount":sum(map(len,groups.values())),"missingCells":cells-sum(map(len,groups.values())),"missingCountries":sorted(COUNTRIES-set(groups))}
def acquire(name):
    dataset,variants,_=SOURCES[name];errors=[]
    for filters in variants:
        url=BASE+dataset+"?"+urlencode([("lang","en"),("sinceTimePeriod","2010")]+list(filters.items())+[("geo",g) for g in sorted(COUNTRIES)])
        try:
            with urlopen(Request(url,headers={"Accept":"application/json","User-Agent":"Nordl public statistics research"}),timeout=60) as r:
                if r.status!=200 or urlparse(r.geturl()).hostname!="ec.europa.eu":raise ValueError("source response")
                raw=r.read(MAX_BYTES+1)
            if not 0<len(raw)<=MAX_BYTES:raise ValueError("source size")
            result=normalize(name,filters,json.loads(raw))
        except (HTTPError,ValueError,KeyError) as e:
            errors.append(str(e));print("H120_VARIANT_REJECTED "+str(e),flush=True);continue
        result.update(sourceUrl=url,sourceSha256=hashlib.sha256(raw).hexdigest(),retrievedAt=datetime.now(timezone.utc).isoformat())
        encoded=(json.dumps(result,ensure_ascii=True,separators=(",",":"),allow_nan=False)+"\n").encode()
        Path("h120-"+name+"-source.json").write_bytes(raw);Path("h120-"+name+"-normalized.json").write_bytes(encoded)
        print("H120_INCOME_RECEIPT "+json.dumps({"source":name,"rows":result["observationCount"],"countries":len(result["series"]),"missingCountries":result["missingCountries"],"sourceSha256":result["sourceSha256"],"snapshotSha256":hashlib.sha256(encoded).hexdigest(),"first":min(s["observations"][0][0] for s in result["series"]),"last":max(s["observations"][-1][0] for s in result["series"]),"filters":filters,"latest":[[s["geo"],s["observations"][-1]] for s in result["series"]]}),flush=True)
        return
    raise ValueError("no valid source variant: "+"; ".join(errors))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("source",choices=SOURCES);a=p.parse_args();acquire(a.source)
