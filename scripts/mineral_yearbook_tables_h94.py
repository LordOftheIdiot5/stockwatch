"""Download exact catalogue-advertised USGS CC0 tables and inspect source schema.
Review only: no inferred owner, capacity, unit or duplicate-year merge.
"""
import csv,io,json,hashlib
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.parse import urlparse
from collections import Counter
from mineral_yearbooks_h94 import ITEMS,fetch_catalog,review
EXPECTED={"2019":{"2019_MYBviii_Table1_08-21-2025.csv":3325364,"2019_MYBviii_table1_08-21-2025.xml":44896},"2024":{"2024MYBv3_Production_table.csv":4285468,"2024MYBv3_Facilities_table.csv":7724775,"2024_MYBv3_metadata.xml":83730}}
def inspect_csv(raw):
    try:s=raw.decode("utf-8-sig")
    except UnicodeDecodeError:s=raw.decode("cp1252")
    reader=csv.DictReader(io.StringIO(s),strict=True)
    fields=reader.fieldnames or []
    if not fields or len(fields)>200 or len(set(fields))!=len(fields) or any(not k.strip() for k in fields):raise ValueError("CSV header")
    counts=Counter();examples=[];n=0
    for row in reader:
        n+=1
        if n>500000 or None in row or any(v is None for v in row.values()):raise ValueError("row bounds")
        counts.update(k for k,v in row.items() if v.strip())
        if len(examples)<2:examples.append({k:v[:240] for k,v in row.items()})
    if not n:raise ValueError("empty table")
    return {"rows":n,"fields":fields,"nonemptyByField":dict(counts),"examples":examples}
def get_file(year,f):
    name=f["name"];size=EXPECTED[year][name]
    if f.get("size")!=size:raise ValueError("changed advertised size")
    with urlopen(Request(f["url"],headers={"User-Agent":"Nordl public statistics research","Accept-Encoding":"identity"}),timeout=90) as r:
        if r.status!=200 or urlparse(r.geturl()).hostname!="www.sciencebase.gov":raise ValueError("file response")
        raw=r.read(size+1)
    if len(raw)!=size:raise ValueError("file size")
    return raw
def main():
    directory=Path("h94-yearbook-raw-review");directory.mkdir(exist_ok=True)
    receipts=[]
    for year in ITEMS:
        doc,digest=fetch_catalog(year)
        catalog=review(doc,year)
        files={f["name"]:f for f in catalog["files"]}
        if not EXPECTED[year].keys()<=files.keys():raise ValueError("missing advertised file")
        for name in EXPECTED[year]:
            raw=get_file(year,files[name]);(directory/name).write_bytes(raw)
            receipt={"year":year,"name":name,"bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest(),"catalogSha256":digest,"published":False}
            if name.endswith(".csv"):receipt.update(inspect_csv(raw))
            receipts.append(receipt);print("H94_YEARBOOK_TABLE "+json.dumps(receipt,ensure_ascii=True),flush=True)
    (directory/"receipts.json").write_text(json.dumps(receipts,indent=2,ensure_ascii=True)+"\n",encoding="utf-8")
if __name__=="__main__":main()
