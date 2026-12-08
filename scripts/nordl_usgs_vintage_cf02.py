"""CF02d supplementary source evidence: inert workbook parts and prior MCS vintages.
Read official source metadata and bounded CSV files. No normalization admission,
historical splice, executable embedded content, archive write or publication.
"""
import csv,hashlib,io,json,re,sys,zipfile
from urllib.parse import urlsplit
from urllib.request import Request,build_opener
from nordl_usgs_history_cf02 import NoRedirect
ITEMS={
 "lithium_2024":("65b7d7ffd34e36a39045b4e8","LITHIUM",2024,"P144BA54"),
 "nickel_2024":("65b7d826d34e36a39045b4f6","NICKEL",2024,"P144BA54"),
 "rare_earths_2024":("65b7d85dd34e36a39045b50b","RARE EARTHS",2024,"P144BA54"),
 "nickel_2022":("61ead35bd34e8b818ad9f3e1","NICKEL",2022,"P9KKMCP4"),
}
HOSTS={"www.sciencebase.gov","sciencebase.gov"}
MAX=2*1024*1024
def check(ok,reason):
    if not ok:raise ValueError(reason)
def embedded_inventory(raw):
    parts=[]
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        infos=z.infolist()
        check(len(infos)<=128 and sum(x.file_size for x in infos)<=32*1024*1024,"workbook bound")
        for info in infos:
            name=info.filename
            if not (name.startswith("xl/embeddings/") or
                    re.fullmatch(r"xl/(?:comments[0-9]+|comments/comment[0-9]+|threadedComments/threadedComment[0-9]+)\.xml",name)):continue
            check(info.file_size<=MAX and not info.flag_bits&1,"embedded part bound")
            data=z.read(info)
            fmt=("ole_compound" if data.startswith(bytes.fromhex("d0cf11e0a1b11ae1")) else
                 "zip_package" if data.startswith(b"PK\x03\x04") else
                 "xml" if name.endswith(".xml") else "unclassified")
            parts.append({"part":name,"format":fmt,"bytes":len(data),"sha256":hashlib.sha256(data).hexdigest(),
                          "executed":False,"definitionReviewComplete":False})
    check(len(parts)<=32,"embedded count")
    return {"parts":parts,"embeddedDocumentationInspected":False,"archiveWritten":False}
def url_ok(url,item,metadata=False):
    u=urlsplit(url)
    return (u.scheme=="https" and u.hostname in HOSTS and u.netloc==u.hostname and not u.fragment
        and (u.path=="/catalog/item/"+item and u.query=="format=json" if metadata else
             u.path in ("/catalog/file/get/"+item,"/catalog/file/download/"+item)
             and bool(u.query) and len(u.query)<=2048))
def fetch(url,item,metadata=False):
    check(url_ok(url,item,metadata),"endpoint scope")
    with build_opener(NoRedirect()).open(Request(url,headers={"User-Agent":"Nordl USGS historical statistics research",
         "Accept":"application/json" if metadata else "text/csv,application/octet-stream"}),timeout=15) as resp:
        check(resp.status==200 and resp.geturl()==url,"response scope")
        raw=resp.read(MAX+1)
    check(0<len(raw)<=MAX,"response bound")
    return raw
def metadata(raw,key):
    item,mineral,edition,doi=ITEMS[key]
    doc=json.loads(raw)
    check(doc.get("id")==item and doc.get("title","").strip().upper()==
          f"MINERAL COMMODITY SUMMARIES {edition} - {mineral} DATA RELEASE","catalog identity")
    files=doc.get("files",[])
    check(isinstance(files,list) and 0<len(files)<=40,"file catalog")
    out=[];csvs=[]
    for f in files:
        name=f.get("name","")
        check(isinstance(name,str) and 0<len(name)<=200 and "/" not in name and "\\" not in name,"file name")
        url=f.get("url") or f.get("downloadUri") or ""
        out.append({"name":name,"size":f.get("size"),"csv":name.lower().endswith(".csv"),"endpointAccepted":isinstance(url,str) and url_ok(url,item)})
        if name.lower().endswith(".csv") and isinstance(url,str) and url_ok(url,item):
            csvs.append((name,url))
    check(len(csvs)<=3,"CSV file count")
    return {"key":key,"id":item,"title":doc["title"],"doi":"https://doi.org/10.5066/"+doi,
        "catalogUrl":"https://data.usgs.gov/datacatalog/data/USGS%3A"+item,
        "metadataSha256":hashlib.sha256(raw).hexdigest(),"files":out},csvs
def inspect_csv(raw,name,edition):
    text=raw.decode("utf-8-sig")
    reader=csv.reader(io.StringIO(text,newline=""))
    head=next(reader,[])
    check(0<len(head)<=160 and all(isinstance(x,str) and len(x)<=300 for x in head),"CSV header")
    rows=0;bad=0;periods=set();year_cols=[]
    for i,x in enumerate(head):
        if x.strip().casefold() in {"year","period","reference year","data year"}:
            year_cols.append(i)
        m=re.fullmatch(r"(20[0-9]{2})(?:[eE]|_e)?",x.strip())
        if m and 1990<=int(m[1])<=edition:periods.add(int(m[1]))
    for row in reader:
        rows+=1
        check(rows<=20000 and len(row)<=160 and all(len(x)<=32000 for x in row),"CSV row bound")
        if len(row)!=len(head):bad+=1;continue
        for i in year_cols:
            v=row[i].strip()
            m=re.fullmatch(r"(20[0-9]{2})(?:[eE]|_e)?",v)
            if m and 1990<=int(m[1])<=edition:periods.add(int(m[1]))
    check(rows>0,"empty CSV")
    return {"file":name,"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw),"headers":head,
            "sourceRows":rows,"nonRectangularRows":bad,"yearCandidates":sorted(periods),
            "numericObservationsAdmitted":0,"scope":"schema_review_only"}
def review(key):
    item,_,edition,_=ITEMS[key]
    raw=fetch("https://www.sciencebase.gov/catalog/item/"+item+"?format=json",item,True)
    result,files=metadata(raw,key)
    result["csvReviews"]=[]
    for name,url in files:
        try:result["csvReviews"].append(inspect_csv(fetch(url,item),name,edition))
        except Exception as exc:result["csvReviews"].append({"file":name,"status":"unavailable","errorType":type(exc).__name__})
    result.update(spliceApproved=False,archiveWritten=False,publicPublication=False)
    return result
def main():
    # Report individual acquisition failures without treating missing data as zero.
    # This is a review probe, not the existing three-workbook acceptance gate.
    for key in ITEMS:
        try:print("CF02_USGS_VINTAGE "+json.dumps(review(key),sort_keys=True),flush=True)
        except Exception as exc:
            print("CF02_USGS_VINTAGE_UNAVAILABLE "+json.dumps({"key":key,"errorType":type(exc).__name__,
              "admittedObservations":0,"spliceApproved":False},sort_keys=True),flush=True)
if __name__=="__main__":main()
