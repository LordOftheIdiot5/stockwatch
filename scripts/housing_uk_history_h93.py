"""Review a decade of the exact official UK HPI release; not a public snapshot."""
import json,hashlib
from pathlib import Path
from datetime import datetime,timezone
from urllib.request import Request,urlopen
from collections import Counter
from housing_uk_n78 import URL,MAX,normalize,TARGET
def main():
    with urlopen(Request(URL,headers={"User-Agent":"Nordl public statistics research","Accept-Encoding":"identity"}),timeout=120) as r:
        if r.status!=200 or r.geturl()!=URL:raise ValueError("source response")
        raw=r.read(MAX+1)
    if not 0<len(raw)<=MAX:raise ValueError("source size")
    stamp=datetime.now(timezone.utc).isoformat()
    d=normalize(raw,stamp,start="2016-09",end="2026-09",max_rows=20000)
    old=normalize(raw,stamp)
    oldkeys={tuple(r[:7]):r[7:] for r in old["rows"]}
    newkeys={tuple(r[:7]):r[7:] for r in d["rows"]}
    if len(newkeys)!=len(d["rows"]) or any(newkeys.get(k)!=v for k,v in oldkeys.items()):raise ValueError("overlap changed")
    coverage={k:sorted({r[5] for r in d["rows"] if r[1]==k and r[4]=="All property types" and r[6]=="price-gbp"}) for k in TARGET}
    if not all(len(v)>=120 and v[0]=="2016-09" and v[-1]=="2026-09" for v in coverage.values()):raise ValueError("incomplete decade")
    out=json.dumps(d,ensure_ascii=True,separators=(",",":"),allow_nan=False)
    Path("housing-uk-h93-review.json").write_text(out+"\n",encoding="utf-8")
    print("H93_UK_HISTORY "+json.dumps({"rows":len(d["rows"]),"oldRows":len(oldkeys),"additionalRows":len(d["rows"])-len(oldkeys),"periods":{k:len(v) for k,v in coverage.items()},"first":"2016-09","last":"2026-09","missingCells":d["missingCells"],"sourceSha256":hashlib.sha256(raw).hexdigest(),"snapshotSha256":hashlib.sha256(out.encode()).hexdigest(),"published":False}),flush=True)
if __name__=="__main__":main()
