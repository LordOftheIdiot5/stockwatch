"""USGS PP1802 global deposit/mine/district source discovery, not current mine status."""
import hashlib,json,re,io,zipfile,math
from pathlib import Path
from collections import Counter
from urllib.request import Request,urlopen
from urllib.parse import urlparse,parse_qs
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
def select_archive(receipt):
    matches=[f for f in receipt["files"] if f["name"]=="PP1802_CritMin_Shapefiles.zip"]
    if len(matches)!=1:raise ValueError("archive identity")
    f=matches[0];p=urlparse(f["url"])
    q=parse_qs(p.query,strict_parsing=True)
    if p.path!="/catalog/file/get/"+ITEM or set(q)!={"f"} or len(q["f"])!=1 or not re.fullmatch(r"__disk__[a-f0-9/]{10,100}",q["f"][0]):raise ValueError("archive selector")
    if not isinstance(f["size"],int) or not 0<f["size"]<=MAX:raise ValueError("archive size")
    return f
def unpack(raw):
    import shapefile
    layers=[]
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names={x.filename:x for x in z.infolist() if not x.is_dir()}
        if len(names)>100 or sum(x.file_size for x in names.values())>32*1024*1024:raise ValueError("zip bounds")
        if any(Path(n).is_absolute() or ".." in Path(n).parts or "\\" in n for n in names):raise ValueError("zip path")
        for name in sorted(n for n in names if n.lower().endswith(".shp")):
            prefix=name[:-4]
            components={ext:next((n for n in names if n.casefold()==(prefix+ext).casefold()),None) for ext in (".shp",".shx",".dbf",".prj")}
            if any(v is None for v in components.values()):raise ValueError("missing shapefile component")
            prj=z.read(components[".prj"]).decode("utf-8-sig")
            kwargs={ext[1:]:io.BytesIO(z.read(components[ext])) for ext in (".shp",".shx",".dbf")}
            try:
                reader=shapefile.Reader(**kwargs,encoding="utf-8")
                records=list(reader.iterShapeRecords())
            except UnicodeDecodeError:
                for v in kwargs.values():v.seek(0)
                reader=shapefile.Reader(**kwargs,encoding="cp1252")
                records=list(reader.iterShapeRecords())
            if not 0<len(records)<=20000:raise ValueError("record bound")
            fields=[x[0] for x in reader.fields[1:]]
            kinds=Counter(x.shape.shapeTypeName for x in records)
            if set(kinds)-{"POINT","MULTIPOINT","POLYGON","POINTZ","MULTIPOINTZ","POLYGONZ","NULL"}:raise ValueError("unexpected geometry")
            # Preserve the source CRS and geometries. Do not silently interpret projected coordinates as longitude/latitude.
            features=[]
            for record in records:
                shape=record.shape
                if any(not math.isfinite(float(v)) for pt in shape.points for v in pt):raise ValueError("nonfinite coordinate")
                features.append({"properties":dict(zip(fields,record.record)),"shapeType":shape.shapeTypeName,"points":[[float(v) for v in pt] for pt in shape.points],"parts":[int(v) for v in shape.parts] if hasattr(shape,"parts") else []})
            layers.append({"name":name,"crsWkt":prj,"fields":fields,"count":len(records),"geometryTypes":dict(kinds),"features":features})
        if not layers:raise ValueError("no shapefile")
    return layers
def main():
    with urlopen(Request(URL,headers={"User-Agent":"Nordl public statistics research","Accept-Encoding":"identity"}),timeout=45) as r:
        if r.status!=200 or r.geturl()!=URL:raise ValueError("catalog response")
        raw=r.read(MAX+1)
    if not 0<len(raw)<=MAX:raise ValueError("catalog size")
    d=inspect(json.loads(raw));d["metadataSha256"]=hashlib.sha256(raw).hexdigest()
    print("N81_MINERAL_CATALOG "+json.dumps(d,ensure_ascii=True),flush=True)
    f=select_archive(d)
    with urlopen(Request(f["url"],headers={"User-Agent":"Nordl public statistics research","Accept-Encoding":"identity"}),timeout=45) as r:
        if r.status!=200 or r.geturl()!=f["url"]:raise ValueError("archive response")
        blob=r.read(MAX+1)
    if len(blob)!=f["size"]:raise ValueError("archive length")
    layers=unpack(blob)
    receipt={"source":d,"archiveSha256":hashlib.sha256(blob).hexdigest(),"layers":layers}
    Path("n81-mineral-geography-review.json").write_text(json.dumps(receipt,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")
    print("N81_MINERAL_GEOMETRY "+json.dumps({"archiveSha256":receipt["archiveSha256"],"layers":[{k:v for k,v in x.items() if k!="features"} for x in layers]},ensure_ascii=True),flush=True)
if __name__=="__main__":main()
