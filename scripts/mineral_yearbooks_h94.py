"""Review official yearbook catalogues before normalizing production and facilities."""
import json,hashlib,re
from urllib.request import Request,urlopen
from urllib.parse import urlparse
from pathlib import Path
ITEMS={"2019":"67febb3cd4be02350c2609bc","2024":"6a8490171ba49b3133cd8055"}
def fetch_catalog(year):
    ident=ITEMS[year]
    url="https://www.sciencebase.gov/catalog/item/"+ident+"?format=json"
    with urlopen(Request(url,headers={"User-Agent":"Nordl public statistics research","Accept":"application/json"}),timeout=60) as r:
        if r.status!=200 or urlparse(r.geturl()).hostname!="www.sciencebase.gov":raise ValueError("catalog response")
        raw=r.read(8*1024*1024+1)
    if not 0<len(raw)<=8*1024*1024:raise ValueError("catalog size")
    return json.loads(raw),hashlib.sha256(raw).hexdigest()
def review(doc,year):
    if doc.get("id")!=ITEMS[year] or "Minerals Yearbook" not in doc.get("title","") or year not in doc["title"]:raise ValueError("catalog identity")
    files=[]
    for f in doc.get("files",[]):
        name=f.get("name","");url=f.get("url","")
        if not name or len(name)>240 or "/" in name or not isinstance(url,str):raise ValueError("file descriptor")
        p=urlparse(url)
        if p.scheme!="https" or p.hostname!="www.sciencebase.gov" or not p.path.startswith("/catalog/file/get/"+ITEMS[year]):raise ValueError("file endpoint")
        files.append({"name":name,"size":f.get("size"),"url":url,"contentType":f.get("contentType")})
    if not files or len(files)>200:raise ValueError("file count")
    return {"year":year,"id":doc["id"],"title":doc["title"],"files":files,"rightsReview":"Source-specific metadata must be reviewed before publication","published":False}
def main():
    out=[]
    for year in ITEMS:
        doc,digest=fetch_catalog(year)
        result=review(doc,year)|{"catalogSha256":digest}
        out.append(result)
        print("H94_YEARBOOK_CATALOG "+json.dumps(result,ensure_ascii=True),flush=True)
    Path("h94-yearbook-catalog-review.json").write_text(json.dumps(out,indent=2)+"\n")
if __name__=="__main__":main()
