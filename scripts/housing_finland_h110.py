"""Acquire StatFin official chained indices and municipal price history, independent source scopes."""
import json,re,math,hashlib
from pathlib import Path
from urllib.error import HTTPError
from housing_finland_review_n77 import get,BASE
from housing_source_review_n77 import categories
TARGET={"whole country","greater helsinki","helsinki","espoo","vantaa","tampere","turku","oulu","jyväskylä","kuopio","lahti"}
def acquire(table):
    for url in (BASE+table+".px",BASE+"statfin_ashi_pxt_"+table+".px"):
        try:meta_raw=get(url);break
        except HTTPError as e:
            if e.code!=404 or url.endswith("pxt_"+table+".px"):raise
    meta=json.loads(meta_raw);roles={};labels={};q=[]
    for v in meta["variables"]:
        c=v["code"];keys=v["values"];names=v["valueTexts"];title=v["text"].lower()
        if len(keys)!=len(names) or len(set(keys))!=len(keys):raise ValueError("metadata")
        labels[c]=dict(zip(keys,names))
        if title=="region" or title=="municipality":role="region";chosen=[k for k,n in labels[c].items() if n.casefold() in TARGET]
        elif title in {"quarter","year"}:role="time";chosen=[k for k in keys if re.fullmatch(r"20\d\d(?:Q[1-4])?",k) and 2015<=int(k[:4])<=2026]
        elif title=="information":
            role="metric"
            if table=="15it":chosen=[k for k,n in labels[c].items() if n in {"Price index of old dwellings in housing companies (2015=100)","Real price index of old dwellings in housing companies (2015=100)"}]
            else:chosen=[k for k,n in labels[c].items() if "price per square meter" in n.lower() or "price per square metre" in n.lower() or "number of sales" in n.lower()]
        elif title=="number of rooms":role="rooms";chosen=[k for k,n in labels[c].items() if n.casefold() in {"total","all","all room counts","number of rooms total"} or "total" in n.casefold()]
        elif title=="building type":role="type";chosen=keys
        else:raise ValueError("unknown dimension "+title)
        if not chosen or role in roles:raise ValueError("selection "+title+" "+str(names[:8]))
        roles[role]=c;q.append({"code":c,"selection":{"filter":"item","values":chosen}})
    if not {"region","time","metric"}<=roles.keys() or math.prod(len(x["selection"]["values"]) for x in q)>20000:raise ValueError("query bound")
    raw=get(url,{"query":q,"response":{"format":"json-stat2"}});doc=json.loads(raw);dims=doc["id"];sizes=doc["size"]
    if set(dims)!=set(roles.values()) or math.prod(sizes)>20000:raise ValueError("response schema")
    keys={d:categories(doc,d)[0] for d in dims}
    if any(len(keys[d])!=n or any(k not in labels[d] for k in keys[d]) for d,n in zip(dims,sizes)):raise ValueError("categories")
    rows=[];values=doc["value"];items=values.items() if isinstance(values,dict) else enumerate(values);status=doc.get("status",{})
    for pos,value in items:
        i=int(pos)
        if not 0<=i<math.prod(sizes):raise ValueError("index")
        if value is None:continue
        if type(value) not in (int,float) or not math.isfinite(value) or value<0:raise ValueError("value")
        coords={}
        for d,n in reversed(list(zip(dims,sizes))):coords[d]=keys[d][i%n];i//=n
        geo=coords[roles["region"]];period=coords[roles["time"]]
        seg=labels[roles["type"]][coords[roles["type"]]] if "type" in roles else "Source total"
        metric=labels[roles["metric"]][coords[roles["metric"]]]
        flag=status.get(str(pos),"") if isinstance(status,dict) else status[int(pos)] if isinstance(status,list) and int(pos)<len(status) else ""
        rows.append([geo,labels[roles["region"]][geo],seg,period,metric,value,flag,labels[roles["time"]][period]])
    if not rows or len(set(tuple(x[:5]) for x in rows))!=len(rows):raise ValueError("no or duplicate rows")
    return {"source":"Statistics Finland","table":table,"license":"CC BY 4.0","url":url,"sha256":hashlib.sha256(raw).hexdigest(),"metadataSha256":hashlib.sha256(meta_raw).hexdigest(),"rows":rows,"missingCells":math.prod(sizes)-len(rows)}
def main():
    out=Path("h110-finland-review");out.mkdir(exist_ok=True)
    for table in ("15it","13mx"):
        try:
            d=acquire(table);s=json.dumps(d,ensure_ascii=True,separators=(",",":"),allow_nan=False);(out/(table+".json")).write_text(s+"\n")
            rows=d["rows"];print("H110_ACQUIRED "+json.dumps({"table":table,"rows":len(rows),"missing":d["missingCells"],"periods":sorted({r[3] for r in rows}),"geographies":sorted({r[1] for r in rows}),"metrics":sorted({r[4] for r in rows}),"sha256":d["sha256"],"examples":rows[:3]}),flush=True)
            for i in range(0,len(s),6000):print("H110_CHUNK "+json.dumps({"table":table,"offset":i,"content":s[i:i+6000]}),flush=True)
        except Exception as e:print("H110_SOURCE_ERROR "+json.dumps({"table":table,"error":type(e).__name__,"detail":str(e)[:250]}),flush=True)
    if not list(out.glob("*.json")):raise ValueError("all sources failed")
if __name__=="__main__":main()
