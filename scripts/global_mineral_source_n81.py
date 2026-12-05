"""USGS PP1802 global deposit/mine/district source discovery, not current mine status."""
import hashlib,json,re
from urllib.request import Request,urlopen
from urllib.parse import urlparse
ITEM="594d3c8ee4b062508e39b332"
URL="https://www.sciencebase.gov/catalog/item/"+ITEM+"?format=json"
MAX=2*1024*1024
def inspect(doc):
    if doc.get("id")!=ITEM:raise ValueError("catalog identity")
    title=doc.get("title","")
    if "Global Distribution" not in title or "Critical Minerals" not in title:raise ValueError("catalog title")
    files=[]
    for f in doc.get("files",[]):
        name=f.get("name","");url=f.get("url","")
        if not name or len(name)>300 or "/" in name or "\\" in name:raise ValueError("file name")
        p=urlparse(url)
        if p.scheme!="https" or p.hostname!="www.sciencebase.gov" or p.username or p.password or p.fragment:raise ValueError("file host")
        files.append({"name":name,"size":f.get("size"),"contentType":f.get("contentType"),"url":url})
    children=bool(doc.get("hasChildren"))
    if not files and not children:raise ValueError("empty catalogue")
    return {"id":ITEM,"title":title,"doi":"10.5066/F7GH9GQR","license":"CC0-1.0","referencePeriod":"2017","files":files,"hasChildren":children,"published":False}
def main():
    with urlopen(Request(URL,headers={"User-Agent":"Nordl public statistics research","Accept-Encoding":"identity"}),timeout=45) as r:
        if r.status!=200 or r.geturl()!=URL:raise ValueError("catalog response")
        raw=r.read(MAX+1)
    if not 0<len(raw)<=MAX:raise ValueError("catalog size")
    d=inspect(json.loads(raw));d["metadataSha256"]=hashlib.sha256(raw).hexdigest()
    print("N81_MINERAL_CATALOG "+json.dumps(d,ensure_ascii=True),flush=True)
if __name__=="__main__":main()
