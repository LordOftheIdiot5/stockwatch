"""Build reviewed CC0 USGS and attributed official housing snapshots.
Public statistical aggregates only. Preserve units, metric, geography and flags.
"""
import csv,io,json,hashlib,math,re,argparse
from pathlib import Path
from datetime import datetime,timezone
from urllib.request import Request,urlopen
import mining_source_review_n76 as m
import housing_finland_review_n77 as f
import housing_source_review_n77 as e
FOCUS={"copper","lithium","nickel","cobalt","graphite","rare earths","iron ore","bauxite and alumina"}
def mining(raw,stamp):
    r=m.review(raw)
    rows=[]
    for x in csv.DictReader(io.StringIO(raw.decode(r["encoding"]))):
        if x["MCS chapter"].strip().lower() not in FOCUS:continue
        if not x["Section"].startswith("World"):continue
        # Exact source text, no conversions or aggregate arithmetic.
        rows.append([x[k] for k in m.FIELDS])
    if not rows or len(rows)>2500:raise ValueError("mineral projection")
    return {"schemaVersion":1,"source":"USGS Mineral Commodity Summaries 2026","sourceUrl":"https://www.usgs.gov/data/mineral-commodity-summaries-2026-data-release","license":"CC0-1.0","sha256":r["sha256"],"retrievedAt":stamp,"sourceRows":r["counts"]["rows"],"sourceNumeric":r["counts"].get("numeric",0),"sourceChapters":r["chapters"],"fields":m.FIELDS,"rows":rows}
def cells(doc,labels=None):
    dims=doc["id"];sizes=doc["size"]
    if len(dims)!=len(sizes) or math.prod(sizes)>2000000 or len(set(dims))!=len(dims):raise ValueError("dimensions")
    cats={d:e.categories(doc,d) for d in dims}
    if any(len(cats[d][0])!=n for d,n in zip(dims,sizes)):raise ValueError("category count")
    values=doc["value"];items=values.items() if isinstance(values,dict) else enumerate(values)
    status=doc.get("status",{})
    for k,v in items:
        if v is None:continue
        i=int(k)
        if not 0<=i<math.prod(sizes) or type(v) not in (int,float) or not math.isfinite(v):raise ValueError("cell")
        c={}
        for d,n in reversed(list(zip(dims,sizes))):c[d]=cats[d][0][i%n];i//=n
        names={d:(labels or {}).get(d,cats[d][1]).get(code,code) for d,code in c.items()}
        flag=status.get(str(k),"") if isinstance(status,dict) else status[int(k)] if isinstance(status,list) and int(k)<len(status) else ""
        yield c,names,v,flag
def housing(fin_raw,roles,labels,euro_raw,stamp):
    fin=json.loads(fin_raw);eur=json.loads(euro_raw)
    fr=f.summarize(fin,roles,labels);er=e.review(eur)
    records=[]
    for c,n,v,flag in cells(fin,labels):
        metric=n[roles["metric"]]
        kind="price" if metric.startswith("Average price per square metre") else "index" if metric.startswith("Price index") else "sales-agents" if "through real estate agents" in metric else "sales-tax" if "asset transfer tax" in metric else None
        if kind is None:raise ValueError("unknown Finnish measure")
        if kind=="price" and v<=0:continue
        geo=n[roles["region"]];period=c[roles["month"]]
        records.append(["FI",c[roles["region"]],geo,"metro" if geo.startswith("Greater") else "city",n[roles["type"]],period,kind,v,flag,"preliminary" if n[roles["month"]].endswith("*") else ""])
    for c,n,v,flag in cells(eur):
        if c.get("freq")!="A" or "cities" not in c or c["unit"] not in {"I25_A_AVG","RCH_A_AVG"}:raise ValueError("Eurostat scope")
        records.append(["EU",c["cities"],n["cities"],"greater city" if "greater city" in n["cities"] else "city",n["purchase"],c["time"],"index" if c["unit"]=="I25_A_AVG" else "annual-change",v,flag,""])
    if len(records)>10000:raise ValueError("housing projection")
    return {"schemaVersion":1,"retrievedAt":stamp,"fields":["source","geoCode","geography","geoType","segment","period","metric","value","flag","periodStatus"],"sources":{"FI":{"name":"Statistics Finland, StatFin 15iq","url":"https://pxdata.stat.fi/PxWeb/pxweb/en/StatFin/StatFin__ashi/?tablelist=true","license":"CC BY 4.0","sha256":hashlib.sha256(fin_raw).hexdigest(),"notes":"Existing housing-company dwellings. Price levels EUR/m²; index 2025=100. Agent and asset transfer tax transaction counts are distinct, not additive."},"EU":{"name":"Eurostat prc_hpi_cap_a","url":"https://ec.europa.eu/eurostat/databrowser/view/prc_hpi_cap_a/default/table?lang=en","license":"Eurostat reuse policy; attribution required","sha256":hashlib.sha256(euro_raw).hexdigest(),"updated":er["updated"],"notes":"Annual average index 2025=100 or annual rate of change. Not price per square metre."}},"rows":records}
def main():
    a=argparse.ArgumentParser();a.add_argument("--out",required=True);a.add_argument("--emit",action="store_true");args=a.parse_args()
    out=Path(args.out);out.mkdir(parents=True,exist_ok=True)
    stamp=datetime.now(timezone.utc).isoformat()
    raw=m.get(m.choose(json.loads(m.get(m.ROOT+m.ITEM+"?format=json",2*1024*1024))),m.MAX)
    meta=json.loads(f.get(f.URLS[0]));q,roles,labels=f.query(meta)
    fin=f.get(f.URLS[0],q)
    with urlopen(Request(e.URL,headers={"User-Agent":"Nordl public statistics research","Accept":"application/json"}),timeout=45) as r:
        if r.status!=200 or r.geturl()!=e.URL:raise ValueError("Eurostat response")
        eur=r.read(e.MAX+1)
    if not 0<len(eur)<=e.MAX:raise ValueError("Eurostat bound")
    docs={"materials-n77.json":mining(raw,stamp),"housing-n77.json":housing(fin,roles,labels,eur,stamp)}
    for name,doc in docs.items():
        content=json.dumps(doc,ensure_ascii=True,separators=(",",":"),allow_nan=False)
        if len(content)>800000:raise ValueError("snapshot size")
        (out/name).write_text(content+"\n",encoding="utf-8")
        print("N77_SNAPSHOT "+json.dumps({"name":name,"rows":len(doc["rows"]),"sha256":hashlib.sha256(content.encode()).hexdigest()}),flush=True)
        if args.emit:
            # Only public aggregate data. Escape as JSON strings to preserve chunk boundaries.
            for i in range(0,len(content),6000):
                print("N77_PUBLIC_CHUNK "+json.dumps({"name":name,"offset":i,"text":content[i:i+6000]}),flush=True)
if __name__=="__main__":main()
