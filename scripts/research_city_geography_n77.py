"""Public-domain Natural Earth city reference points; not municipality boundary centroids."""
import argparse,hashlib,json,math,unicodedata
from pathlib import Path
from urllib.request import Request,urlopen
URL="https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson/ne_10m_populated_places_simple.geojson"
MAX=18*1024*1024
# Source geography label, country, exact accepted populated-place aliases.
TARGETS=[
("Helsinki","Finland",["Helsinki"]),("Greater Helsinki","Finland",["Helsinki"]),("Vantaa","Finland",["Vantaa"]),("Tampere","Finland",["Tampere"]),("Turku","Finland",["Turku"]),("Oulu","Finland",["Oulu"]),
("Sofia","Bulgaria",["Sofia"]),("Dublin (greater city)","Ireland",["Dublin"]),("Vilnius","Lithuania",["Vilnius"]),("Luxembourg (greater city)","Luxembourg",["Luxembourg"]),("Ljubljana","Slovenia",["Ljubljana"]),
("Oslo - Oslove","Norway",["Oslo"]),("Bergen","Norway",["Bergen"]),("Trondheim - Tråante","Norway",["Trondheim"]),("Stavanger","Norway",["Stavanger"]),("Kristiansand","Norway",["Kristiansand"]),("Sandnes","Norway",["Sandnes"]),("Tromsø","Norway",["Tromsø","Tromso"]),("Bærum","Norway",["Sandvika"]),("Drammen","Norway",["Drammen"]),("Fredrikstad","Norway",["Fredrikstad"]),("Lillestrøm","Norway",["Lillestrøm","Lillestrom"]),("Sarpsborg","Norway",["Sarpsborg"]),("Skien","Norway",["Skien"]),("Tønsberg","Norway",["Tønsberg","Tonsberg"]),("Ålesund","Norway",["Ålesund","Alesund"])]
def norm(s):return unicodedata.normalize("NFC",str(s)).casefold().strip()
def project(doc):
    if doc.get("type")!="FeatureCollection" or not 1<=len(doc.get("features",[]))<=10000:raise ValueError("geo schema")
    candidates={}
    for f in doc["features"]:
        prop={k.lower():v for k,v in f["properties"].items()}
        geom=f["geometry"]
        if geom["type"]!="Point":raise ValueError("point")
        lon,lat=geom["coordinates"]
        if not (math.isfinite(lon) and math.isfinite(lat) and -180<=lon<=180 and -90<=lat<=90):raise ValueError("coordinate")
        country=norm(prop.get("adm0name",""))
        for name in {norm(prop.get("name","")),norm(prop.get("nameascii","")),norm(prop.get("namepar",""))}-{""}:
            candidates.setdefault((country,name),[]).append((round(lon,6),round(lat,6),str(prop.get("name",""))))
    rows=[];missing=[]
    for geo,country,aliases in TARGETS:
        hits={(lon,lat,name) for alias in aliases for lon,lat,name in candidates.get((norm(country),norm(alias)),[])}
        if len(hits)!=1:
            missing.append({"geography":geo,"country":country,"reason":"ambiguous" if hits else "not found"});continue
        lon,lat,name=next(iter(hits))
        rows.append({"geography":geo,"country":country,"place":name,"lon":lon,"lat":lat,"scope":"representative populated-place point; not boundary or property location"})
    if not rows:raise ValueError("no matched points")
    return {"schemaVersion":1,"source":"Natural Earth 1:10m populated places simple, v5.1.2","license":"Public domain","sourceUrl":URL,"rows":rows,"unmatched":missing}
def main():
    a=argparse.ArgumentParser();a.add_argument("--out",required=True);args=a.parse_args()
    with urlopen(Request(URL,headers={"User-Agent":"Nordl public geography research"}),timeout=45) as r:
        if r.status!=200 or r.geturl()!=URL:raise ValueError("response")
        raw=r.read(MAX+1)
    if not 0<len(raw)<=MAX:raise ValueError("source size")
    d=project(json.loads(raw));d["sha256"]=hashlib.sha256(raw).hexdigest()
    Path(args.out).write_text(json.dumps(d,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("N77_CITY_GEOGRAPHY "+json.dumps(d,ensure_ascii=True),flush=True)
if __name__=="__main__":main()
