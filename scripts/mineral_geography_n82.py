"""Create a checked public geological reference snapshot from the exact reviewed USGS archive.
No operating-status or ownership claims. Coordinates retain source geometry and attributes.
"""
import json,hashlib,math,sqlite3
from pathlib import Path
from collections import Counter
ARCHIVE="441b009107c1e7f32529026d04c996c4fc1d0db5faeec7068f3aeb89ed5bebdc"
CRS='GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",SPHEROID["WGS_1984",6378137.0,298.257223563]],PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]'
FIELDS=["DEPOSIT_NA","CRITICAL_M","DEPOSIT_TY","LATITUDE","LONGITUDE","LOCATION","LOC_DETAIL"]
def normalize(d,strict=True):
    if d["archiveSha256"]!=ARCHIVE or d["source"]["id"]!="594d3c8ee4b062508e39b332" or d["source"]["license"]!="CC0-1.0":raise ValueError("archive identity")
    layers={x["name"]:x for x in d["layers"]}
    if set(layers)!={"PP1802_CritMin_pts.shp","PP1802_CritMin_polys.shp"}:raise ValueError("layer identity")
    rows=[];counts=Counter()
    for name,kind,expected in [("PP1802_CritMin_pts.shp","POINT",2121),("PP1802_CritMin_polys.shp","POLYGON",4)]:
        layer=layers[name];fields=FIELDS+(["SHAPE_Leng","SHAPE_Area"] if kind=="POLYGON" else [])
        if layer["crsWkt"]!=CRS or layer["fields"]!=fields or layer["count"]!=len(layer["features"]) or (strict and layer["count"]!=expected):raise ValueError("layer contract")
        for i,f in enumerate(layer["features"],1):
            p=f["properties"];pts=f["points"];parts=f["parts"]
            bad=[pt for pt in pts if len(pt)!=2 or not all(isinstance(v,(int,float)) and math.isfinite(v) for v in pt) or not -180<=pt[0]<=180 or not -90<=pt[1]<=90]
            if set(p)!=set(fields) or f["shapeType"]!=kind or not pts or bad:
                print("N82_GEOMETRY_REVIEW "+json.dumps({"layer":name,"ordinal":i,"properties":p,"fields":fields,"actualKind":f["shapeType"],"pointCount":len(pts),"invalidCoordinates":bad[:12]},ensure_ascii=True),flush=True)
                raise ValueError("record geometry")
            if kind=="POINT":
                if len(pts)!=1 or parts:raise ValueError("point")
            else:
                if not parts or parts[0]!=0 or sorted(set(parts))!=parts or parts[-1]>=len(pts):raise ValueError("parts")
                for a,b in zip(parts,parts[1:]+[len(pts)]):
                    if b-a<4 or pts[a]!=pts[b-1]:raise ValueError("polygon ring")
            if not isinstance(p["DEPOSIT_NA"],str) or not p["DEPOSIT_NA"].strip():raise ValueError("name")
            # Layer ordinal identifies a record in this exact archive, not a persistent mine identity.
            rows.append({"id":("point-" if kind=="POINT" else "district-")+str(i),"kind":kind,"properties":p,"coordinates":pts,"parts":parts})
            counts[kind]+=1
    return {"schemaVersion":1,"source":"USGS PP1802 global critical mineral geography","sourceUrl":"https://doi.org/10.5066/F7GH9GQR","license":"CC0-1.0","referencePeriod":"2017","archiveSha256":ARCHIVE,"crs":"EPSG:4326","counts":dict(counts),"rows":rows}
def main():
    d=normalize(json.loads(Path("n81-mineral-geography-review.json").read_text()))
    raw=json.dumps(d,ensure_ascii=True,separators=(",",":"),allow_nan=False)
    Path("mineral-geography-n82.json").write_text(raw+"\n",encoding="utf-8")
    db=sqlite3.connect("mineral-geography-n82.sqlite")
    with db:
        db.execute("CREATE TABLE source(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
        db.executemany("INSERT INTO source VALUES(?,?)",[(k,str(d[k])) for k in ("source","sourceUrl","license","referencePeriod","archiveSha256","crs")])
        db.execute("CREATE TABLE feature(id TEXT PRIMARY KEY,kind TEXT NOT NULL,name TEXT NOT NULL,commodity TEXT,deposit_type TEXT,location TEXT,record_json TEXT NOT NULL)")
        db.executemany("INSERT INTO feature VALUES(?,?,?,?,?,?,?)",[(r["id"],r["kind"],r["properties"]["DEPOSIT_NA"],r["properties"]["CRITICAL_M"],r["properties"]["DEPOSIT_TY"],r["properties"]["LOCATION"],json.dumps(r,ensure_ascii=True,allow_nan=False)) for r in d["rows"]])
        db.execute("CREATE INDEX feature_commodity ON feature(commodity)")
        db.execute("CREATE INDEX feature_location ON feature(location)")
        assert db.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
        assert [json.loads(r[0]) for r in db.execute("SELECT record_json FROM feature ORDER BY rowid")]==d["rows"]
    db.close()
    # Bounded deterministic receipts permit exact snapshot recovery without guessing data.
    print("N82_MINERAL_SUMMARY "+json.dumps({"rows":len(d["rows"]),"counts":d["counts"],"commodityLabels":len(set(r["properties"]["CRITICAL_M"] for r in d["rows"])),"locationLabels":len(set(r["properties"]["LOCATION"] for r in d["rows"])),"sha256":hashlib.sha256(raw.encode()).hexdigest(),"bytes":len(raw),"integrity":True}),flush=True)
    for i in range(0,len(raw),8000): print("N82_MINERAL_CHUNK "+json.dumps({"offset":i,"content":raw[i:i+8000]},ensure_ascii=True),flush=True)
if __name__=="__main__":main()
