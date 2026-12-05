"""Produce a compact, lossless field projection for review of public facility search.
Original source remains in the raw review artifact; no current ownership or status inference.
"""
import csv,io,json,hashlib,xml.etree.ElementTree as ET
from pathlib import Path
from collections import Counter,defaultdict
SHA="2d6848d75544feca715843a47a031f593bd3310c1cff865deb967486b901f10b"
META_SHA="734ba58ac0450991553b1b9b942823009b7f22247c9dcf89e39461b6a130b46e"
TARGET={"copper","lithium","nickel","iron ore","bauxite"}
FIELDS=["Global Entry","USGS Facility ID","Facility Name","Feature Type","Country (Short Form) or Locality","Level 2 (Commodity)","Level 3 (Type)","Level 4 (Phase)","Level 5 (Form)","Descriptor","Commodity Unit","Commodity Unit Classification","Commodity Footnote","Annual Production Capacity","Capacity Unit","Capacity Code","Shared Capacity","Capacity Notes","Facility Status","Location Description","Location Notes","Location Footnote","First-Level Administrative Division Name","Major Operating Company","Company Footnote","Currentness Date","Data Source 1","Data Source 2"]+[k for i in range(1,9) for k in (f"Equity Owner {i}",f"Share of Equity Owner {i}")]
def load(raw):
    try:s=raw.decode("utf-8-sig")
    except UnicodeDecodeError:s=raw.decode("cp1252")
    reader=csv.DictReader(io.StringIO(s),strict=True)
    if not set(FIELDS)<=set(reader.fieldnames or []) or len(set(reader.fieldnames))!=len(reader.fieldnames):raise ValueError("fields")
    rows=[];seen=set()
    for r in reader:
        if len(rows)>=30000 or None in r or any(v is None for v in r.values()) or not r[FIELDS[0]].strip() or not r[FIELDS[1]].strip() or r[FIELDS[0]] in seen:raise ValueError("record")
        seen.add(r[FIELDS[0]]);rows.append([r[k] for k in FIELDS])
    return rows
def compact(rows):
    # Dictionary encoding preserves exact source strings, including unknown codes and flags.
    strings=[""];ids={"":0};packed=[]
    for row in rows:
        if len(row)!=len(FIELDS):raise ValueError("width")
        a=[]
        for v in row:
            if v not in ids:ids[v]=len(strings);strings.append(v)
            a.append(ids[v])
        packed.append(a)
    if [[strings[i] for i in a] for a in packed]!=rows:raise ValueError("round trip")
    return {"schemaVersion":1,"encoding":"string-dictionary-v1","source":"USGS 2024 International Minerals Yearbook","sourceUrl":"https://doi.org/10.5066/P1KEQASH","license":"CC0-1.0","sourceSha256":SHA,"metadataSha256":META_SHA,"fields":FIELDS,"strings":strings,"records":packed,"uniqueFacilityIds":len({r[1] for r in rows}),"note":"Historical source-reported facility/product records. Assumed active is not verified current operation. Capacity is source-reported, not actual output. Never sum shared capacity; unknown codes preserved."}
def inspect_metadata(raw):
    root=ET.fromstring(raw);out=[]
    for attr in root.iter():
        if attr.tag.split("}")[-1].lower()!="attr":continue
        label=next((x.text or "" for x in attr if x.tag.split("}")[-1].lower()=="attrlabl"),"")
        if any(s in label.lower() for s in ("capacity","equity","facility status","currentness","global entry","facility id")):
            out.append({"label":label,"text":" ".join(t.strip() for t in attr.itertext() if t.strip())[:3500]})
    return out
def main():
    directory=Path("h94-yearbook-raw-review")
    raw=(directory/"2024MYBv3_Facilities_table.csv").read_bytes()
    meta=(directory/"2024_MYBv3_metadata.xml").read_bytes()
    if hashlib.sha256(raw).hexdigest()!=SHA or hashlib.sha256(meta).hexdigest()!=META_SHA:raise ValueError("source vintage")
    rows=load(raw)
    if len(rows)!=14752 or len({r[1] for r in rows})!=12027:raise ValueError("receipt mismatch")
    definitions=inspect_metadata(meta)
    print("H95_METADATA_REVIEW "+json.dumps(definitions,ensure_ascii=True),flush=True)
    out=Path("h95-facility-projection");out.mkdir(exist_ok=True)
    grouped=defaultdict(list)
    for r in rows:grouped[r[4]].append(r)
    index=[]
    for i,(country,a) in enumerate(sorted(grouped.items())):
        d=compact(a);s=json.dumps(d,ensure_ascii=True,separators=(",",":"),allow_nan=False);name=f"country-{i:03}.json"
        (out/name).write_text(s+"\n",encoding="utf-8")
        index.append({"country":country,"file":name,"records":len(a),"uniqueFacilityIds":d["uniqueFacilityIds"],"sha256":hashlib.sha256(s.encode()).hexdigest()})
    (out/"index.json").write_text(json.dumps({"schemaVersion":1,"sourceSha256":SHA,"records":len(rows),"uniqueFacilityIds":12027,"countries":index,"published":False},ensure_ascii=True)+"\n")
    labels=Counter(r[5] for r in rows)
    print("H95_COMMODITY_LABELS "+json.dumps(labels,ensure_ascii=True),flush=True)
    pilot=[r for r in rows if r[5].strip().lower() in TARGET]
    if not pilot:raise ValueError("no selected source labels")
    d=compact(pilot);d["scope"]="Selected source commodity labels only"
    s=json.dumps(d,ensure_ascii=True,separators=(",",":"),allow_nan=False)
    (out/"priority-commodities.json").write_text(s+"\n",encoding="utf-8")
    print("H95_PROJECTION "+json.dumps({"sourceRecords":len(rows),"sourceFacilityIds":12027,"countryShards":len(index),"pilotRows":len(pilot),"pilotFacilityIds":d["uniqueFacilityIds"],"pilotLabels":dict(Counter(r[5] for r in pilot)),"pilotBytes":len(s),"pilotSha256":hashlib.sha256(s.encode()).hexdigest(),"published":False}),flush=True)
    # Bounded receipts for a separately reviewed public integration.
    if len(s)<=900000:
        for i in range(0,len(s),6000):print("H95_PILOT_CHUNK "+json.dumps({"offset":i,"content":s[i:i+6000]}),flush=True)
    else:print("H95_PILOT_CHUNKS_OMITTED size exceeds review bound",flush=True)
if __name__=="__main__":main()
