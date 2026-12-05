"""Official SSB municipal dwelling transaction price and count snapshot, CC BY 4.0."""
import argparse,hashlib,json,math,re
from pathlib import Path
from datetime import datetime,timezone
from urllib.request import Request,urlopen
URL="https://data.ssb.no/api/v0/en/table/14310"
TARGET={"0301":"Oslo","4601":"Bergen","5001":"Trondheim","1103":"Stavanger","4204":"Kristiansand","1108":"Sandnes","5501":"Tromsø","3201":"Bærum","3301":"Drammen","3107":"Fredrikstad","3205":"Lillestrøm","3105":"Sarpsborg","4003":"Skien","3905":"Tønsberg","1508":"Ålesund"}
MAX=4*1024*1024
def get(body=None):
    data=None if body is None else json.dumps(body).encode()
    with urlopen(Request(URL,data=data,headers={"User-Agent":"Nordl public statistics research","Content-Type":"application/json","Accept":"application/json"}),timeout=45) as r:
        if r.status!=200 or r.geturl()!=URL:raise ValueError("unexpected source response")
        raw=r.read(MAX+1)
    if not 0<len(raw)<=MAX:raise ValueError("source size")
    return raw
def query(meta):
    roles={};labels={};selections=[]
    if len(meta["variables"])!=4:raise ValueError("variable count")
    for v in meta["variables"]:
        code=v["code"];keys=v["values"];names=v["valueTexts"]
        if len(keys)!=len(names) or len(set(keys))!=len(keys):raise ValueError("category order")
        labels[code]=dict(zip(keys,names))
        lc=code.lower()
        if lc=="region":
            role="region";selected=[k for k in keys if k in TARGET and re.match(r"^"+re.escape(TARGET[k])+r"(?:$|[ (–-])",labels[code][k])]
            print("N77_SSB_TARGET_LABELS "+json.dumps({k:labels[code].get(k) for k in TARGET},ensure_ascii=False),flush=True)
        elif lc in {"boligtype","bolig","dwellingtype","typebolig"}:
            role="segment";selected=keys
        elif lc=="contentscode":
            role="metric";selected=[k for k,n in labels[code].items() if ("price" in n.lower() and ("square metre" in n.lower() or "square meter" in n.lower())) or ("number" in n.lower() and ("sales" in n.lower() or "transactions" in n.lower()))]
        elif lc=="tid" or v.get("time") is True:
            role="period";selected=[k for k in keys if re.fullmatch(r"20\d\d[KQ][1-4]",k)]
        else:raise ValueError("unknown variable")
        if not selected or role in roles:raise ValueError("missing role "+role)
        roles[role]=code;selections.append({"code":code,"selection":{"filter":"item","values":selected}})
    if set(roles)!={"region","segment","metric","period"} or math.prod(len(x["selection"]["values"]) for x in selections)>20000:raise ValueError("query bound")
    return {"query":selections,"response":{"format":"json-stat2"}},roles,labels
def normalize(doc,roles,labels,stamp,raw_hash):
    from housing_source_review_n77 import categories
    dims=doc["id"];sizes=doc["size"]
    if set(dims)!=set(roles.values()) or len(dims)!=4 or math.prod(sizes)>20000:raise ValueError("response schema")
    keys={d:categories(doc,d)[0] for d in dims}
    if any(len(keys[d])!=n or any(k not in labels[d] for k in keys[d]) for d,n in zip(dims,sizes)):raise ValueError("response categories")
    rows=[];missing=0
    values=doc["value"];items=values.items() if isinstance(values,dict) else enumerate(values)
    status=doc.get("status",{})
    for pos,value in items:
        i=int(pos)
        if not 0<=i<math.prod(sizes):raise ValueError("index")
        if value is None:missing+=1;continue
        if type(value) not in (int,float) or not math.isfinite(value) or value<0:raise ValueError("value")
        coords={}
        for d,n in reversed(list(zip(dims,sizes))):coords[d]=keys[d][i%n];i//=n
        geo=coords[roles["region"]];segment=labels[roles["segment"]][coords[roles["segment"]]]
        metric=labels[roles["metric"]][coords[roles["metric"]]]
        kind="price-nok" if "price" in metric.lower() else "sales"
        if geo not in TARGET or (kind=="price-nok" and value<=0):raise ValueError("scope")
        period=coords[roles["period"]].replace("K","Q")
        if not re.fullmatch(r"20\d\dQ[1-4]",period):raise ValueError("period")
        flag=status.get(str(pos),"") if isinstance(status,dict) else status[int(pos)] if isinstance(status,list) and int(pos)<len(status) else ""
        rows.append(["NO",geo,labels[roles["region"]][geo],"municipality",segment,period,kind,value,flag,""])
    if not rows or not any(r[6]=="price-nok" for r in rows):raise ValueError("no price levels")
    return {"schemaVersion":1,"retrievedAt":stamp,"fields":["source","geoCode","geography","geoType","segment","period","metric","value","flag","periodStatus"],"sources":{"NO":{"name":"Statistics Norway, StatBank 14310","url":"https://www.ssb.no/en/statbank1/table/14310/","license":"CC BY 4.0","sha256":raw_hash,"notes":"Municipal existing dwelling average registered purchase price per square metre, NOK/m²; quarterly. Sales counts separate. No FX conversion or combination with Finnish monthly prices."}},"rows":rows,"explicitNulls":missing,"missingCells":math.prod(sizes)-len(rows)}
def main():
    a=argparse.ArgumentParser();a.add_argument("--out",required=True);a.add_argument("--emit",action="store_true");args=a.parse_args()
    meta=json.loads(get());print("N77_SSB_METADATA "+json.dumps([{"code":v["code"],"text":v["text"],"examples":list(zip(v["values"],v["valueTexts"]))[:5]} for v in meta["variables"]]),flush=True)
    q,roles,labels=query(meta);raw=get(q)
    d=normalize(json.loads(raw),roles,labels,datetime.now(timezone.utc).isoformat(),hashlib.sha256(raw).hexdigest())
    s=json.dumps(d,ensure_ascii=True,separators=(",",":"),allow_nan=False)
    if len(s)>400000:raise ValueError("snapshot size")
    Path(args.out).write_text(s+"\n",encoding="utf-8")
    latest=max(r[5] for r in d["rows"])
    print("N77_SSB_RESULT "+json.dumps({"rows":len(d["rows"]),"municipalities":sorted({r[2] for r in d["rows"]}),"periods":sorted({r[5] for r in d["rows"]}),"latestPrices":[r for r in d["rows"] if r[5]==latest and r[6]=="price-nok"],"sha256":hashlib.sha256(s.encode()).hexdigest()}),flush=True)
    if args.emit:
        for i in range(0,len(s),6000):print("N77_SSB_CHUNK "+json.dumps({"offset":i,"text":s[i:i+6000]}),flush=True)
if __name__=="__main__":main()
