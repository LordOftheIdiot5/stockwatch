"""Bounded BM010 source review; no public publication or recurring collection."""
import csv, hashlib, io, json, re
from decimal import Decimal, InvalidOperation
from urllib.request import Request, urlopen
BASE="https://api.statbank.dk/v1/s20/"
SOURCE="https://rkr.statistikbank.dk/BM010"
TARGET={"København","Frederiksberg","Aarhus","Odense","Aalborg","Esbjerg","Randers","Kolding","Horsens","Vejle","Roskilde","Silkeborg","Herning","Helsingør","Viborg"}
MAX=2*1024*1024

def read(endpoint, body=None):
    url=BASE+endpoint
    req=Request(url,data=None if body is None else json.dumps(body).encode(),headers={"User-Agent":"Nordl public statistics research","Content-Type":"application/json","Accept-Encoding":"identity"})
    with urlopen(req,timeout=45) as r:
        if r.status!=200 or r.geturl()!=url: raise ValueError("unexpected source response")
        raw=r.read(MAX+1)
    if not 0<len(raw)<=MAX: raise ValueError("response bound")
    return raw

def select(meta, start_year=2025):
    if meta.get("id","").upper()!="BM010": raise ValueError("table identity")
    dims={v["id"].upper():v for v in meta["variables"]}
    if set(dims)!={"OMR20","EJKAT20","PRIS20","TID"}: raise ValueError("dimension identity")
    maps={k:{str(x["id"]):x["text"] for x in d["values"]} for k,d in dims.items()}
    for k,d in dims.items():
        if len(maps[k])!=len(d["values"]): raise ValueError("duplicate metadata ID")
    # Require exact source municipality labels, never substitute region or metro.
    areas={k:v for k,v in maps["OMR20"].items() if v in TARGET or (k=="751" and v=="Århus")}
    if not areas or len(set(areas.values()))!=len(areas): raise ValueError("municipality match")
    periods={k:v for k,v in maps["TID"].items() if re.fullmatch(r"20\d\dK[1-4]",k) and start_year<=int(k[:4])<=2026}
    if not periods or len(periods)>4*(2027-start_year): raise ValueError("period match")
    if not 1<=len(maps["EJKAT20"])<=5 or not 1<=len(maps["PRIS20"])<=8: raise ValueError("category bound")
    chosen={"OMR20":areas,"EJKAT20":maps["EJKAT20"],"PRIS20":maps["PRIS20"],"TID":periods}
    query={"table":"BM010","format":"CSV","lang":"da","variables":[{"code":dims[k]["id"],"values":list(v)} for k,v in chosen.items()]}
    return chosen,query

def parse(raw, chosen):
    s=raw.decode("utf-8-sig")
    reader=csv.reader(io.StringIO(s),delimiter=";",strict=True)
    fields=next(reader)
    if len(fields)!=5 or len(set(fields))!=5 or fields[-1].strip().upper() not in {"INDHOLD","CONTENT","VALUE"}: raise ValueError("CSV schema")
    # API columns are expected in requested order; verify each against its own source labels.
    keys=list(chosen)
    allowed=[set(chosen[k])|set(chosen[k].values()) for k in keys]
    seen=set(); observations=[]; missing=[]
    for row in reader:
        if len(row)!=5 or any(row[i] not in allowed[i] for i in range(4)): raise ValueError("row outside requested source dimensions")
        key=tuple(row[:4])
        if key in seen: raise ValueError("duplicate observation")
        seen.add(key)
        raw_value=row[4].strip()
        try: value=Decimal(raw_value.replace(",","."))
        except InvalidOperation:
            if raw_value not in {"","..","...",".","-","—"}: raise ValueError("unknown nonnumeric value")
            missing.append(row);continue
        if not value.is_finite() or value<0: raise ValueError("numeric domain")
        observations.append(row)
    expected=1
    for v in chosen.values(): expected*=len(v)
    if len(seen)!=expected or not observations: raise ValueError("incomplete rectangular source response")
    return {"fields":fields,"numericRows":len(observations),"missingRows":len(missing),"observations":observations,"missing":missing}

def main():
    raw=read("tableinfo/BM010?lang=da&format=JSON")
    meta=json.loads(raw)
    print("N80_BM010_METADATA "+json.dumps({"id":meta.get("id"),"unit":meta.get("unit"),"updated":meta.get("updated"),"variables":meta.get("variables")},ensure_ascii=True),flush=True)
    chosen,q=select(meta)
    if len(chosen["OMR20"])!=len(TARGET): raise ValueError("incomplete municipality coverage")
    data=read("data",q)
    receipt=parse(data,chosen)
    receipt.update({"source":"Finans Danmark, Boligmarkedsstatistikken BM010","sourceUrl":SOURCE,"sourceUnit":meta.get("unit"),"updated":meta.get("updated"),"metadataSha256":hashlib.sha256(raw).hexdigest(),"dataSha256":hashlib.sha256(data).hexdigest(),"dimensions":chosen,"published":False})
    print("N80_BM010_RESULT "+json.dumps(receipt,ensure_ascii=True),flush=True)

if __name__=="__main__": main()
