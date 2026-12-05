"""Bounded OECD national housing affordability data review. Never infer a city buyer's market."""
import csv,io,json,hashlib,math,re
from collections import Counter
from urllib.request import Request,urlopen
from urllib.parse import urlparse
from pathlib import Path
COUNTRIES={"FIN","NOR","SWE","DNK","NLD","GBR","DEU","FRA","ESP","ITA","AUT","BEL","CHE","CZE","EST","GRC","HUN","IRL","ISL","LTU","LUX","LVA","POL","PRT","SVK","SVN"}
MEASURES={"HPI_YDH","HPI_RPI"}
URL="https://sdmx.oecd.org/public/rest/data/OECD.ECO.MPD,DSD_AN_HOUSE_PRICES@DF_HOUSE_PRICES,1.0/"+ "+".join(sorted(COUNTRIES))+".Q.HPI_YDH+HPI_RPI.IX?startPeriod=2010-Q1&dimensionAtObservation=AllDimensions&format=csvfilewithlabels"
def review(raw):
    reader=csv.DictReader(io.StringIO(raw.decode("utf-8-sig")),strict=True)
    fields=reader.fieldnames or []
    print("H93_OECD_FIELDS "+json.dumps(fields),flush=True)
    required={"REF_AREA","FREQ","MEASURE","UNIT_MEASURE","TIME_PERIOD","OBS_VALUE"}
    if not required<=set(fields) or len(fields)!=len(set(fields)):raise ValueError("CSV schema")
    rows=[];seen=set();missing=0
    for i,r in enumerate(reader):
        if i>=20000 or None in r or any(v is None for v in r.values()):raise ValueError("CSV bounds")
        if r["REF_AREA"] not in COUNTRIES or r["FREQ"]!="Q" or r["MEASURE"] not in MEASURES or r["UNIT_MEASURE"]!="IX" or not re.fullmatch(r"20\d\d-Q[1-4]",r["TIME_PERIOD"]) or r["TIME_PERIOD"]<"2010-Q1":raise ValueError("scope")
        k=tuple(r[c] for c in ("REF_AREA","MEASURE","TIME_PERIOD"))
        if k in seen:raise ValueError("duplicate or additional dimension")
        seen.add(k)
        if not r["OBS_VALUE"].strip():missing+=1;continue
        v=float(r["OBS_VALUE"])
        if not math.isfinite(v) or v<=0:raise ValueError("ratio value")
        rows.append(r)
    if not rows:raise ValueError("no observations")
    return rows,{"columns":fields,"rows":len(rows),"missingCells":missing,"series":dict(Counter(r["REF_AREA"]+":"+r["MEASURE"] for r in rows)),"first":min(r["TIME_PERIOD"] for r in rows),"last":max(r["TIME_PERIOD"] for r in rows),"published":False,"scope":"national quarterly index, not city affordability or buyer bargaining power"}
def main():
    with urlopen(Request(URL,headers={"User-Agent":"Nordl public statistics research","Accept":"text/csv"}),timeout=90) as r:
        if r.status!=200 or urlparse(r.geturl()).hostname!="sdmx.oecd.org":raise ValueError("source response")
        raw=r.read(8*1024*1024+1)
    if not 0<len(raw)<=8*1024*1024:raise ValueError("source size")
    rows,receipt=review(raw)
    Path("h93-oecd-affordability-review.json").write_text(json.dumps({"url":URL,"sha256":hashlib.sha256(raw).hexdigest(),"receipt":receipt,"rows":rows},ensure_ascii=True)+"\n")
    print("H93_OECD_AFFORDABILITY "+json.dumps(receipt|{"sha256":hashlib.sha256(raw).hexdigest(),"sample":rows[:1]},ensure_ascii=True),flush=True)
    from collections import defaultdict
    groups=defaultdict(list)
    for r in rows:
        groups[(r["REF_AREA"],r["MEASURE"])].append([r["TIME_PERIOD"],float(r["OBS_VALUE"]),r.get("OBS_STATUS",""),r.get("OBS_STATUS_LABEL","")])
    compact={"schemaVersion":1,"source":"OECD Analytical house price indicators","sourceUrl":URL,"terms":"https://www.oecd.org/en/about/terms-conditions.html","sha256":hashlib.sha256(raw).hexdigest(),"retrievedAt":__import__("datetime").datetime.now(__import__("datetime").timezone.utc).date().isoformat(),"scope":"National quarterly indices, 2015=100; not absolute ratios or city affordability","observationCount":len(rows),"groups":[[list(k),sorted(v)] for k,v in sorted(groups.items())],"publication":"private_review_only"}
    s=json.dumps(compact,ensure_ascii=True,separators=(",",":"),allow_nan=False)
    Path("h112-affordability-compact.json").write_text(s+"\\n")
    Path("h112-affordability-source.csv").write_bytes(raw)
    print("H112_AFFORDABILITY_RECEIPT "+json.dumps({"rows":len(rows),"groups":len(groups),"sha256":compact["sha256"],"snapshotSha256":hashlib.sha256(s.encode()).hexdigest(),"first":receipt["first"],"last":receipt["last"],"countries":len(set(r["REF_AREA"] for r in rows))}),flush=True)
    for i in range(0,len(s),6000):print("H112_CHUNK "+json.dumps({"offset":i,"content":s[i:i+6000]}),flush=True)
if __name__=="__main__":main()
